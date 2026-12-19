from datetime import timedelta

import pytest

from apps.appointments.models import Appointment
from apps.audit.models import ActivityLog
from apps.queues.models import QueueDay
from apps.queues.services import close_stale_days

from .conftest import NOW, TOMORROW, at, book, client_for, code

pytestmark = pytest.mark.django_db
Status = Appointment.Status


def check_in(shop, reference):
    return client_for(shop.reception).post(shop.url("queue/check-in/"), {"reference": reference})


def board(shop, user=None, **params):
    response = client_for(user or shop.reception).get(shop.url("queue/"), params)
    assert response.status_code == 200, response.data
    return response.data


def test_full_visit_from_walk_in_to_completed(shop, clock):
    shop.start()
    reference = shop.walk_in().data["reference"]
    assert reference.startswith("WLK-")
    called = shop.call_next()
    assert called.data["status"] == "CALLED"
    assert called.data["reference"] == reference
    assert shop.act(reference, "start").data["status"] == "IN_SERVICE"
    clock.shift(timedelta(minutes=15))
    assert shop.act(reference, "complete").data["status"] == "COMPLETED"
    assert code(shop.act(reference, "complete")) == "invalid_status"
    actions = list(ActivityLog.objects.order_by("id").values_list("action", flat=True))
    assert actions == ["queue_started", "walk_in_added", "called", "service_started", "completed"]


def test_order_priority_then_appointment_or_arrival(shop, customer, clock):
    """D5: priority, then appointment time for bookings and arrival time for walk-ins."""
    booked = book(shop, customer, at(10, 40)).data["reference"]
    late = book(shop, customer, at(11)).data["reference"]
    shop.start()
    check_in(shop, booked)  # early: keeps 10:40
    early_walk_in = shop.walk_in(phone="03000000001").data["reference"]  # 10:00
    clock.move_to(at(10, 50), tick=False)
    late_walk_in = shop.walk_in(phone="03000000002").data["reference"]  # 10:50
    clock.move_to(at(11, 10), tick=False)
    check_in(shop, late)  # ten minutes late: counts from 11:10
    urgent = shop.walk_in(
        phone="03000000003", is_priority=True, priority_reason="Severe pain"
    ).data["reference"]
    order = [visit["reference"] for visit in board(shop)["waiting"]]
    assert order == [urgent, early_walk_in, booked, late_walk_in, late]


def test_lines_are_separate_per_professional(shop):
    shop.start()
    shop.walk_in(phone="03000000001")
    shop.walk_in(phone="03000000002")
    shop.walk_in(phone="03000000003", professional=shop.other_doctor.pk)
    rows = board(shop)["waiting"]
    assert [row["people_ahead"] for row in rows] == [0, 1, 0]
    assert shop.call_next().status_code == 200
    assert code(shop.call_next()) == "professional_busy"
    assert shop.call_next(shop.other_doctor).status_code == 200
    assert code(shop.call_next(shop.other_doctor)) == "professional_busy"


def test_future_booking_does_not_join_todays_queue(shop, customer):
    reference = book(shop, customer, at(11, day=TOMORROW)).data["reference"]
    shop.start()
    assert board(shop)["counts"]["waiting"] == 0
    assert board(shop)["counts"]["expected"] == 0
    assert code(check_in(shop, reference)) == "not_today"
    assert code(shop.call_next()) == "line_empty"


def test_check_in_by_qr_link_and_only_once(shop, rival, customer):
    data = book(shop, customer).data
    url = shop.url("queue/check-in/")
    desk = client_for(shop.reception)
    elsewhere = client_for(rival.reception).post(
        rival.url("queue/check-in/"), {"secret": data["tracking_url"]}
    )
    assert elsewhere.status_code == 404
    assert desk.post(url, {"secret": data["tracking_url"]}).data["status"] == "CHECKED_IN"
    assert code(check_in(shop, data["reference"])) == "already_checked_in"
    assert desk.post(url, {}).status_code == 400


def test_queue_states(shop):
    desk = client_for(shop.reception)

    def press(name):
        return desk.post(shop.url(f"queue/{name}/"))

    shop.walk_in()
    assert code(shop.call_next()) == "queue_not_open"
    assert press("start").data["state"] == "OPEN"
    assert code(press("start")) == "invalid_queue_state"
    assert press("pause").data["state"] == "PAUSED"
    assert code(shop.call_next()) == "queue_not_open"
    assert press("resume").data["state"] == "OPEN"
    assert code(press("close")) == "line_not_empty"
    reference = shop.call_next().data["reference"]
    shop.act(reference, "complete")
    assert press("close").data["state"] == "CLOSED"
    assert code(shop.walk_in()) == "business_closed"
    assert press("start").data["state"] == "OPEN"


def test_close_settles_missed_bookings_only(shop, customer, clock):
    shop.start()
    missed = book(shop, customer, at(11)).data["reference"]
    book(shop, customer, at(15))
    clock.move_to(at(12), tick=False)
    desk = client_for(shop.reception)
    assert code(desk.post(shop.url("queue/close/"))) == "bookings_remaining"
    clock.move_to(at(17), tick=False)
    assert desk.post(shop.url("queue/close/")).status_code == 200
    assert Appointment.objects.get(reference=missed).status == Status.NO_SHOW


def test_auto_skip_and_return(shop, clock):
    shop.start()
    first = shop.walk_in(phone="03000000001").data["reference"]
    second = shop.walk_in(phone="03000000002").data["reference"]
    shop.call_next()
    clock.shift(timedelta(minutes=9))
    assert board(shop)["current"][0]["reference"] == first
    clock.shift(timedelta(minutes=2))
    data = board(shop)
    assert data["current"] == []
    assert data["counts"]["skipped"] == 1
    assert ActivityLog.objects.filter(action="skipped", actor=None).count() == 1
    assert shop.call_next().data["reference"] == second
    # The skipped customer returns to the line, in their original place.
    assert shop.act(first, "recall").data["status"] == "CHECKED_IN"
    shop.act(second, "complete")
    assert shop.call_next().data["reference"] == first


def test_customer_being_served_is_never_auto_skipped(shop, clock):
    shop.start()
    reference = shop.walk_in().data["reference"]
    shop.call_next()
    shop.act(reference, "start")
    clock.shift(timedelta(minutes=60))
    assert board(shop)["current"][0]["status"] == "IN_SERVICE"


def test_calling_again_restarts_the_grace_period(shop, clock):
    shop.start()
    reference = shop.walk_in().data["reference"]
    shop.call_next()
    clock.shift(timedelta(minutes=8))
    shop.act(reference, "recall")
    clock.shift(timedelta(minutes=8))
    assert board(shop)["current"][0]["status"] == "CALLED"


def test_staff_run_only_their_own_line(shop):
    shop.start()
    mine = shop.walk_in(phone="03000000001").data["reference"]
    theirs = shop.walk_in(phone="03000000002", professional=shop.other_doctor.pk).data["reference"]
    staff = client_for(shop.staff)
    assert [row["reference"] for row in board(shop, shop.staff)["waiting"]] == [mine]
    assert len(board(shop, shop.staff)["lines"]) == 1
    assert shop.call_next(shop.other_doctor, staff).status_code == 404
    assert shop.call_next(client=staff).data["reference"] == mine
    assert shop.act(mine, "complete", client=staff).status_code == 200
    assert shop.act(theirs, "no-show", client=staff).status_code == 404
    reply = shop.act(mine, "priority", {"is_priority": True, "reason": "x"}, client=staff)
    assert reply.status_code == 403


def test_priority_needs_permission_and_reason(shop):
    assert shop.walk_in(is_priority=True).status_code == 400
    reference = shop.walk_in().data["reference"]
    assert shop.act(reference, "priority", {"is_priority": True}).status_code == 400
    done = shop.act(reference, "priority", {"is_priority": True, "reason": "Urgent case"})
    assert done.data["is_priority"] is True
    assert ActivityLog.objects.get(action="priority_changed").reason == "Urgent case"
    shop.business.settings.allow_priority = False
    shop.business.settings.save()
    reply = shop.act(reference, "priority", {"is_priority": True, "reason": "Again"})
    assert code(reply) == "priority_disabled"


def test_transfer_to_another_professional(shop, customer):
    shop.start()
    reference = book(shop, customer).data["reference"]
    book(shop, customer, professional=shop.other_doctor)  # same time, other line
    data = {"professional": shop.other_doctor.pk, "reason": "Emergency"}
    assert code(shop.act(reference, "transfer", data)) == "slot_unavailable"
    check_in(shop, reference)
    moved = shop.act(reference, "transfer", data)
    assert moved.status_code == 200, moved.data
    assert moved.data["professional"]["id"] == shop.other_doctor.pk
    shop.other_doctor.services.clear()
    back = shop.walk_in(phone="03000000009").data["reference"]
    assert shop.act(back, "transfer", data).status_code == 400


def test_walk_in_settings(shop):
    shop.business.settings.allow_walk_ins = False
    shop.business.settings.save()
    assert code(shop.walk_in()) == "walk_ins_disabled"


def test_walk_in_form_messages(shop):
    fields = shop.walk_in(name="", phone="abc").data["error"]["fields"]
    assert "phone" in fields
    assert "full_name" in fields


def test_unclosed_queue_of_yesterday_is_settled(shop, customer, clock):
    shop.start()
    served = shop.walk_in(phone="03000000001").data["reference"]
    shop.call_next()
    shop.act(served, "start")
    waiting = shop.walk_in(phone="03000000002").data["reference"]
    missed = book(shop, customer).data["reference"]
    assert close_stale_days() == 0
    clock.shift(timedelta(days=1))
    assert client_for(customer).get("/api/v1/appointments/?tab=upcoming").data["count"] == 0
    status = dict(Appointment.objects.values_list("reference", "status"))
    assert status == {served: "COMPLETED", waiting: "CANCELLED", missed: "NO_SHOW"}
    assert QueueDay.objects.get().state == "CLOSED"
    shop.start()
    assert shop.walk_in().data["token"] == "H-101"


def test_board_filters_do_not_change_waits(shop, customer):
    shop.start()
    shop.walk_in()
    reference = book(shop, customer, at(10, 40)).data["reference"]
    check_in(shop, reference)
    data = board(shop, source="ONLINE")
    assert [row["reference"] for row in data["waiting"]] == [reference]
    assert data["waiting"][0]["people_ahead"] == 1


def test_board_unchanged_answers_304(shop, django_assert_max_num_queries):
    shop.start()
    client, url = client_for(shop.reception), shop.url("queue/")
    etag = client.get(url)["ETag"]
    with django_assert_max_num_queries(3):
        assert client.get(url, headers={"if-none-match": etag}).status_code == 304
    shop.walk_in()
    assert client.get(url, headers={"if-none-match": etag}).status_code == 200


def test_board_query_count(shop, django_assert_max_num_queries):
    shop.start()
    for number in range(6):
        shop.walk_in(phone=f"0300000000{number}")
    client = client_for(shop.reception)
    with django_assert_max_num_queries(6):
        assert len(client.get(shop.url("queue/")).data["waiting"]) == 6


def test_wait_estimate(shop, clock):
    shop.start()
    for number in range(3):
        shop.walk_in(phone=f"0300000000{number}")
    waits = [row["wait"] for row in board(shop)["waiting"]]
    # 20 min service + 3 min buffer per person ahead, -15% / +25%, rounded out to 5 minutes.
    assert waits == [
        {"min_minutes": 0, "max_minutes": 0},
        {"min_minutes": 15, "max_minutes": 30},
        {"min_minutes": 35, "max_minutes": 60},
    ]
    reference = shop.call_next().data["reference"]
    shop.act(reference, "start")
    clock.shift(timedelta(minutes=15))
    assert board(shop)["waiting"][0]["wait"] == {"min_minutes": 5, "max_minutes": 10}


def test_posted_delay_counts_down(shop, clock):
    shop.start()
    shop.walk_in()
    desk, url = client_for(shop.reception), shop.url("queue/delay/")
    assert desk.post(url, {"minutes": 20, "message": "Emergency"}).status_code == 200
    assert board(shop)["waiting"][0]["wait"]["max_minutes"] == 25
    clock.shift(timedelta(minutes=20))
    assert board(shop)["waiting"][0]["wait"]["max_minutes"] == 0
    assert desk.post(url, {"minutes": 500}).status_code == 400


def test_booking_wait_never_ends_before_its_time(shop, customer):
    shop.start()
    reference = book(shop, customer, at(12)).data["reference"]
    check_in(shop, reference)
    assert board(shop)["waiting"][0]["wait"] == {"min_minutes": 120, "max_minutes": 120}
    assert at(10) == NOW
