from datetime import timedelta

import pytest

from .conftest import TOMORROW, at, book, client_for, make_user

pytestmark = pytest.mark.django_db


def track_path(visit):
    return f"/api/v1/track/{visit['tracking_url'].rsplit('/', 1)[-1]}/"


def test_typed_token_reveals_nothing_personal(shop, customer):
    book(shop, customer, notes="Private symptom")
    response = client_for().get("/api/v1/track/lookup/", {"token": "h-101"})
    assert response.status_code == 200
    assert set(response.data) == {
        "token",
        "business",
        "business_slug",
        "status",
        "queue_state",
        "serving_token",
        "people_ahead",
        "wait",
    }
    text = str(response.data)
    for private in ("Cara", "Checkup", "0300", "Dr One", "Private", "NXT-"):
        assert private not in text


def test_token_lookup_is_for_today_only(shop, customer):
    book(shop, customer, at(11, day=TOMORROW))
    client = client_for()
    for token in ("H-101", "X-101", "nonsense", ""):
        assert client.get("/api/v1/track/lookup/", {"token": token}).status_code == 404


def test_private_link_shows_details_but_others_stay_anonymous(shop, customer):
    shop.start()
    shop.walk_in(name="Hidden Person")
    visit = book(shop, customer, at(10, 40), notes="Private symptom").data
    client_for(shop.reception).post(shop.url("queue/check-in/"), {"reference": visit["reference"]})
    shop.call_next()
    response = client_for().get(track_path(visit))
    data = response.data
    assert data["visit"]["customer_name"] == "Cara Customer"
    assert (data["stage"], data["people_ahead"], data["serving_token"]) == ("WAITING", 1, "H-101")
    assert [row["is_you"] for row in data["snapshot"]] == [False, True]
    assert "Hidden" not in str(data)
    assert "Private symptom" not in str(data)


def test_tracker_304_until_something_changes(shop, customer):
    visit = book(shop, customer).data
    client, url = client_for(), track_path(visit)
    etag = client.get(url)["ETag"]
    assert client.get(url, headers={"if-none-match": etag}).status_code == 304
    # Proxies may drop the weak marker.
    assert client.get(url, headers={"if-none-match": etag[2:]}).status_code == 304
    shop.start()
    assert client.get(url, headers={"if-none-match": etag}).status_code == 200


def test_details_disappear_a_day_after_the_visit(shop, customer, clock):
    visit = book(shop, customer).data
    client_for(customer).post(f"/api/v1/appointments/{visit['reference']}/cancel/")
    assert client_for().get(track_path(visit)).data["visit"]
    clock.shift(timedelta(hours=25))
    data = client_for().get(track_path(visit)).data
    assert data["visit"] is None
    assert data["status"] == "CANCELLED"
    assert "Cara" not in str(data)


def test_future_booking_shows_no_wait(shop, customer):
    visit = book(shop, customer, at(11, day=TOMORROW)).data
    data = client_for().get(track_path(visit)).data
    assert (data["stage"], data["people_ahead"], data["wait"]) == ("BOOKED", None, None)


def test_preferences_change_only_alerts(shop, customer):
    visit = book(shop, customer).data
    url = f"{track_path(visit)}preferences/"
    response = client_for().patch(url, {"notify_sms": True, "status": "COMPLETED"})
    assert response.data["notify_sms"] is True
    assert response.data["simulated_channels"] == ["sms", "whatsapp"]
    assert client_for().get(track_path(visit)).data["status"] == "CONFIRMED"


def test_wrong_secret(db):
    assert client_for().get("/api/v1/track/not-a-secret/").status_code == 404
    assert make_user("z@example.com")
