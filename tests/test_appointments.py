from datetime import time, timedelta

import pytest
from django.core import mail
from django.db import IntegrityError, transaction

from apps.appointments.models import Appointment
from apps.businesses.models import Break, Closure

from .conftest import MONDAY, NOW, SUNDAY, TOMORROW, at, book, client_for, code, make_user

pytestmark = pytest.mark.django_db
Status = Appointment.Status


def slots(shop, day=MONDAY):
    response = client_for().get(
        f"/api/v1/businesses/{shop.business.slug}/slots/",
        {
            "service": shop.service.pk,
            "professional": shop.doctor.pk,
            "date": str(day),
        },
    )
    assert response.status_code == 200, response.data
    return response.data


def reason_at(data, hour, minute=0):
    stamp = f"T{hour:02}:{minute:02}:00+05:00"
    return next(slot["reason"] for slot in data["slots"] if slot["starts_at"].endswith(stamp))


# --- Slots ---------------------------------------------------------------------------------


def test_slots_explain_why_times_are_blocked(shop, customer):
    Break.objects.create(business=shop.business, starts_at=time(13), ends_at=time(14))
    book(shop, customer, at(15))
    data = slots(shop)
    assert reason_at(data, 9) == "PASSED"
    assert reason_at(data, 10, 20) == "TOO_SOON"
    assert reason_at(data, 10, 40) == ""
    assert reason_at(data, 13, 20) == "BREAK"
    assert reason_at(data, 15) == "BOOKED"
    assert data["slots"][-1]["starts_at"].endswith("T17:40:00+05:00")


def test_closed_days(shop):
    assert slots(shop, SUNDAY)["closed_reason"] == "Closed on Sundays"
    assert slots(shop, SUNDAY)["slots"] == []
    Closure.objects.create(
        business=shop.business, starts_on=TOMORROW, ends_on=TOMORROW, reason="Eid"
    )
    assert slots(shop, TOMORROW)["closed_reason"] == "Eid"
    assert slots(shop, MONDAY + timedelta(days=31))["closed_reason"]
    assert slots(shop, MONDAY - timedelta(days=1))["closed_reason"]


def test_one_professional_on_leave_does_not_close_the_other(shop, customer):
    Closure.objects.create(
        business=shop.business, professional=shop.doctor, starts_on=TOMORROW, ends_on=TOMORROW
    )
    when = at(11, day=TOMORROW)
    assert code(book(shop, customer, when)) == "business_closed"
    assert book(shop, customer, when, shop.other_doctor).status_code == 201


# --- Booking -------------------------------------------------------------------------------


def test_booking_creates_token_reference_and_email(
    shop, customer, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        response = book(shop, customer, notes="Headache")
    assert response.status_code == 201, response.data
    data = response.data
    assert data["status"] == "CONFIRMED"
    assert data["token"] == "H-101"
    assert data["reference"].startswith("NXT-")
    assert data["tracking_url"].startswith("https://app.test/track/")
    assert data["price"] == "1500.00"
    assert mail.outbox[0].to == [customer.email]
    assert data["tracking_url"] in mail.outbox[0].body
    assert "Headache" not in mail.outbox[0].body


def test_booking_needs_an_account(shop):
    assert client_for().post("/api/v1/appointments/", {}).status_code == 401


def test_no_email_to_unconfirmed_address(shop, django_capture_on_commit_callbacks):
    user = make_user("unconfirmed@example.com", verified=False)
    with django_capture_on_commit_callbacks(execute=True):
        assert book(shop, user).status_code == 201
    assert mail.outbox == []
    assert client_for(user).get("/api/v1/notifications/").data["unread_count"] == 1


@pytest.mark.parametrize(
    ("when", "expected"),
    [
        (at(14, day=SUNDAY), "business_closed"),
        (at(9), "slot_unavailable"),
        (at(10, 20), "outside_booking_window"),
        (at(14, 7), "slot_unavailable"),
        (at(20), "slot_unavailable"),
        (at(14, day=MONDAY + timedelta(days=40)), "outside_booking_window"),
        (at(14, day=MONDAY - timedelta(days=2)), "outside_booking_window"),
    ],
)
def test_impossible_times_are_refused(shop, customer, when, expected):
    response = book(shop, customer, when)
    assert response.status_code == 409, response.data
    assert code(response) == expected


def test_double_booking_is_refused(shop, customer):
    assert book(shop, customer).status_code == 201
    other = make_user("other@example.com")
    assert code(book(shop, other)) == "slot_unavailable"
    assert book(shop, other, professional=shop.other_doctor).status_code == 201


def test_database_itself_blocks_overlaps(shop, customer):
    book(shop, customer)
    first = Appointment.objects.get()
    with pytest.raises(IntegrityError, match="no_double_booking"), transaction.atomic():
        Appointment.objects.create(
            **{
                field.attname: getattr(first, field.attname)
                for field in Appointment._meta.concrete_fields
                if field.attname not in ("id", "reference", "tracking_secret", "token_number")
            },
            reference="NXT-XXXXXX",
            tracking_secret="x",
            token_number=999,
        )


def test_pending_then_confirm_or_reject(shop, customer):
    shop.business.settings.auto_confirm = False
    shop.business.settings.save()
    first = book(shop, customer).data
    second = book(shop, customer, at(15)).data
    assert first["status"] == "PENDING"
    desk = client_for(shop.reception)
    url = shop.url("appointments/{}/{}/")
    assert desk.post(url.format(first["reference"], "confirm")).data["status"] == "CONFIRMED"
    assert desk.post(url.format(second["reference"], "reject")).data["status"] == "REJECTED"
    assert code(desk.post(url.format(second["reference"], "confirm"))) == "invalid_status"
    assert book(shop, customer, at(15)).status_code == 201  # the slot is free again


def test_customers_cannot_touch_each_others_bookings(shop, customer):
    reference = book(shop, customer).data["reference"]
    other = client_for(make_user("other@example.com"))
    url = f"/api/v1/appointments/{reference}/"
    assert other.get(url).status_code == 404
    assert other.post(f"{url}cancel/").status_code == 404
    assert other.post(f"{url}reschedule/", {"starts_at": at(16).isoformat()}).status_code == 404


# --- Cancel and reschedule -----------------------------------------------------------------


def test_cancel_releases_the_slot(shop, customer):
    reference = book(shop, customer).data["reference"]
    client = client_for(customer)
    response = client.post(f"/api/v1/appointments/{reference}/cancel/", {"reason": "Busy"})
    assert response.data["status"] == "CANCELLED"
    assert code(client.post(f"/api/v1/appointments/{reference}/cancel/")) == "invalid_status"
    assert book(shop, customer).status_code == 201


def test_cancel_window_applies_to_customers_only(shop, customer):
    reference = book(shop, customer, at(11, 40)).data["reference"]
    response = client_for(customer).post(f"/api/v1/appointments/{reference}/cancel/")
    assert code(response) == "cancel_window_passed"
    response = client_for(shop.reception).post(shop.url(f"appointments/{reference}/cancel/"))
    assert response.data["status"] == "CANCELLED"


def test_reschedule_rules(shop, customer):
    booked = book(shop, customer).data
    client, url = client_for(customer), f"/api/v1/appointments/{booked['reference']}/reschedule/"

    def move(when):
        return client.post(url, {"starts_at": when.isoformat()})

    assert code(move(at(14, day=SUNDAY))) == "business_closed"  # the demo allowed this
    same_day = move(at(16))
    assert same_day.status_code == 200
    assert same_day.data["token"] == booked["token"]
    book(shop, customer, at(11, day=TOMORROW))
    assert code(move(at(11, day=TOMORROW))) == "slot_unavailable"
    next_day = move(at(12, day=TOMORROW))
    assert next_day.data["token"] == "H-102"
    assert next_day.data["date"] == str(TOMORROW)
    assert book(shop, customer, at(16)).status_code == 201  # the old time is free again


def test_tabs_and_search(shop, customer):
    first = book(shop, customer).data
    second = book(shop, customer, at(15)).data
    client = client_for(customer)
    client.post(f"/api/v1/appointments/{second['reference']}/cancel/")

    def found(**params):
        rows = client.get("/api/v1/appointments/", params).data["results"]
        return {row["reference"] for row in rows}

    assert found(tab="upcoming") == {first["reference"]}
    assert found(tab="cancelled") == {second["reference"]}
    assert found(search="h-101") == {first["reference"]}
    assert found(search=second["reference"].lower()) == {second["reference"]}


# --- Business side -------------------------------------------------------------------------


def test_reception_books_for_guest_without_lead_time(shop):
    response = client_for(shop.reception).post(
        shop.url("appointments/"),
        {
            "full_name": "Guest",
            "phone": "0300 7778888",
            "service": shop.service.pk,
            "professional": shop.doctor.pk,
            "starts_at": at(10, 20).isoformat(),
        },
    )
    assert response.status_code == 201, response.data
    assert response.data["source"] == "RECEPTION"


def test_staff_see_only_their_own_visits_and_no_contacts(shop, customer):
    mine = book(shop, customer).data["reference"]
    theirs = book(shop, customer, professional=shop.other_doctor).data["reference"]
    staff = client_for(shop.staff)
    rows = staff.get(shop.url("appointments/")).data["results"]
    assert [row["reference"] for row in rows] == [mine]
    assert rows[0]["customer"] is None
    assert rows[0]["tracking_url"] is None
    assert customer.email not in str(rows)
    assert staff.get(shop.url(f"appointments/{theirs}/")).status_code == 404
    assert staff.get(shop.url("appointments/"), {"search": customer.email}).data["count"] == 0
    desk = client_for(shop.reception).get(shop.url(f"appointments/{mine}/")).data
    assert desk["customer"]["email"] == customer.email


def test_appointment_filters(shop, customer):
    book(shop, customer)
    book(shop, customer, at(11, day=TOMORROW), shop.other_doctor)
    shop.walk_in()
    desk = client_for(shop.reception)

    def count(**params):
        response = desk.get(shop.url("appointments/"), params)
        assert response.status_code == 200, response.data
        return response.data["count"]

    assert count() == 3
    assert count(source="WALK_IN") == 1
    assert count(status="CONFIRMED") == 2
    assert count(date_from=str(TOMORROW), date_to=str(TOMORROW)) == 1
    assert count(professional=shop.other_doctor.pk) == 1
    assert count(search="cara@") == 2
    assert desk.get(shop.url("appointments/"), {"status": "NOPE"}).status_code == 400


def test_appointment_list_query_count(shop, customer, django_assert_max_num_queries):
    for hour in (11, 12, 13, 14, 15):
        book(shop, customer, at(hour))
    desk = client_for(shop.reception)
    with django_assert_max_num_queries(3):
        assert len(desk.get(shop.url("appointments/")).data["results"]) == 5
    with django_assert_max_num_queries(6):
        client_for(customer).get("/api/v1/appointments/")


def test_guest_is_never_linked_to_an_account(shop, customer):
    """Knowing someone's phone or email must not put a walk-in into their account."""
    shop.walk_in(phone=customer.phone, email=customer.email)
    assert client_for(customer).get("/api/v1/appointments/").data["count"] == 0
    rows = client_for(shop.reception).get(shop.url("customers/")).data["results"]
    assert rows[0]["has_account"] is False


def test_customer_history(shop, customer):
    book(shop, customer)
    desk = client_for(shop.reception)
    row = desk.get(shop.url("customers/"), {"search": "cara"}).data["results"][0]
    assert row["visit_count"] == 1
    detail = desk.get(shop.url(f"customers/{row['id']}/")).data
    assert len(detail["visits"]) == 1


def test_rating_only_after_completion(shop, customer, clock):
    reference = book(shop, customer).data["reference"]
    client, url = client_for(customer), f"/api/v1/appointments/{reference}/rating/"
    assert code(client.put(url, {"rating": 5})) == "visit_not_completed"
    Appointment.objects.update(status=Status.COMPLETED, finished_at=NOW)
    assert client.put(url, {"rating": 6}).status_code == 400
    assert client.put(url, {"rating": 5}).data["rating"] == 5
    assert client.put(url, {"rating": 4}).data["rating"] == 4
    card = client_for().get("/api/v1/businesses/").data["results"][0]
    assert (card["rating"], card["rating_count"]) == (4.0, 1)


def test_reception_adds_and_edits_a_guest(shop):
    desk = client_for(shop.reception)
    guest = {"full_name": "Gul Khan", "phone": "03009998887", "notes": "Prefers mornings"}
    row = desk.post(shop.url("customers/"), guest)
    assert row.status_code == 201
    assert desk.post(shop.url("customers/"), guest).data["error"]["fields"]["phone"]

    url = shop.url(f"customers/{row.data['id']}/")
    reply = desk.patch(url, {"full_name": "Gul K. Khan", "notes": ""})
    assert (reply.status_code, reply.data["full_name"], reply.data["notes"]) == (
        200,
        "Gul K. Khan",
        "",
    )


def test_account_holders_keep_control_of_their_contact_details(shop, customer):
    book(shop, customer)
    desk = client_for(shop.reception)
    row = desk.get(shop.url("customers/")).data["results"][0]
    url = shop.url(f"customers/{row['id']}/")
    assert desk.patch(url, {"phone": "03110000000"}).status_code == 400
    assert desk.patch(url, {"phone": row["phone"], "notes": "VIP"}).data["notes"] == "VIP"
    mine = client_for(customer).get("/api/v1/appointments/")
    assert "VIP" not in mine.content.decode()


def test_customer_records_are_for_the_front_desk_of_that_business(shop, rival):
    client_for(shop.reception).post(
        shop.url("customers/"), {"full_name": "Gul Khan", "phone": "03009998887"}
    )
    pk = shop.business.customers.get().pk
    assert client_for(rival.owner).patch(rival.url(f"customers/{pk}/"), {}).status_code == 404
    assert client_for(shop.staff).patch(shop.url(f"customers/{pk}/"), {}).status_code == 403
