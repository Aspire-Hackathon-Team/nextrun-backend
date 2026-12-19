from unittest import mock

import pytest
from django.core import mail
from django.core.management import call_command

from apps.notifications.models import NotificationDelivery

from .conftest import at, book, client_for

pytestmark = pytest.mark.django_db


def test_inboxes_are_separate(shop, rival, customer):
    book(shop, customer)
    mine, desk = client_for(customer), client_for(shop.reception)
    inbox = mine.get("/api/v1/notifications/").data
    assert inbox["unread_count"] == 1
    pk = inbox["results"][0]["id"]
    assert mine.post(f"/api/v1/notifications/{pk}/read/").status_code == 204
    assert mine.get("/api/v1/notifications/?unread=true").data["count"] == 0
    assert desk.get(shop.url("notifications/")).data["unread_count"] == 1
    assert desk.post(shop.url("notifications/read-all/")).status_code == 204
    assert desk.get(shop.url("notifications/")).data["unread_count"] == 0
    stranger = client_for(rival.owner)
    assert stranger.post(f"/api/v1/notifications/{pk}/read/").status_code == 404
    assert stranger.post(rival.url(f"notifications/{pk}/read/")).status_code == 404


def test_approaching_alert_is_sent_once(shop, django_capture_on_commit_callbacks):
    shop.start()
    with django_capture_on_commit_callbacks(execute=True):
        for number in range(4):
            shop.walk_in(phone=f"0300000000{number}", email=f"g{number}@example.com")

    def approaching():
        return [m.to[0] for m in mail.outbox if m.subject.startswith("Your turn is approaching")]

    # Two or fewer people ahead.
    assert approaching() == ["g0@example.com", "g1@example.com", "g2@example.com"]
    with django_capture_on_commit_callbacks(execute=True):
        reference = shop.call_next().data["reference"]
        shop.act(reference, "complete")
    assert approaching() == ["g0@example.com", "g1@example.com", "g2@example.com", "g3@example.com"]


def test_sms_and_whatsapp_are_marked_simulated(shop, customer):
    settings = shop.business.settings
    settings.sms_enabled = settings.whatsapp_enabled = True
    settings.save()
    shop.walk_in(notify_sms=True, notify_whatsapp=True)
    rows = dict(NotificationDelivery.objects.values_list("channel", "status").distinct())
    assert rows == {"SMS": "SIMULATED", "WHATSAPP": "SIMULATED"}
    inbox = client_for(shop.reception).get(shop.url("notifications/"), {"channel": "SMS"})
    assert inbox.data["count"] > 0


def test_email_failure_never_breaks_booking_and_can_be_retried(
    shop, customer, clock, django_capture_on_commit_callbacks
):
    with (
        mock.patch("apps.common.email.send_mail", side_effect=OSError("down")),
        django_capture_on_commit_callbacks(execute=True),
    ):
        assert book(shop, customer).status_code == 201
    delivery = NotificationDelivery.objects.get(channel="EMAIL")
    assert (delivery.status, delivery.error, delivery.attempts) == ("FAILED", "OSError", 1)
    clock.move_to(at(10, 5), tick=False)
    call_command("resend_failed_emails")
    delivery.refresh_from_db()
    assert delivery.status == "SENT"
    assert len(mail.outbox) == 1


def test_email_alerts_can_be_turned_off(shop, customer):
    customer.notify_email = False
    customer.save()
    book(shop, customer)
    assert not NotificationDelivery.objects.filter(channel="EMAIL").exists()


def test_templates(shop, customer):
    owner, url = client_for(shop.owner), shop.url("message-templates/BOOKING_CONFIRMED/")
    bad = owner.put(url, {"body": "Hi {customer.__class__}"})
    assert bad.status_code == 400
    assert owner.put(url, {"body": "Welcome {customer}, token {token}"}).status_code == 200
    book(shop, customer)
    body = client_for(customer).get("/api/v1/notifications/").data["results"][0]["body"]
    assert body == "Welcome Cara Customer, token H-101"
    assert owner.delete(url).status_code == 204
    rows = owner.get(shop.url("message-templates/")).data
    assert all(row["is_default"] for row in rows)


def test_position_updates_come_at_milestones(shop, customer):
    shop.start()
    for number in range(6):
        shop.walk_in(phone=f"0300000000{number}")
    reference = book(shop, customer, at(10, 40)).data["reference"]
    client_for(shop.reception).post(shop.url("queue/check-in/"), {"reference": reference})

    def events():
        rows = client_for(customer).get("/api/v1/notifications/").data["results"]
        return [row["event"] for row in rows if row["event"] != "BOOKING_CONFIRMED"]

    assert events() == []
    for _ in range(2):
        shop.act(shop.call_next().data["reference"], "complete")
    assert events() == ["QUEUE_POSITION"]


def test_missing_email_setup_is_recorded_as_failure(
    shop, customer, settings, django_capture_on_commit_callbacks
):
    settings.EMAIL_BACKEND = "apps.common.email.NotConfiguredBackend"
    with django_capture_on_commit_callbacks(execute=True):
        assert book(shop, customer).status_code == 201
    delivery = NotificationDelivery.objects.get(channel="EMAIL")
    assert (delivery.status, delivery.error) == ("FAILED", "EmailNotConfigured")
