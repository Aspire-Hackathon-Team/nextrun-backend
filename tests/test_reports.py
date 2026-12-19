from datetime import timedelta

import pytest

from apps.reports.views import safe_cell

from .conftest import MONDAY, at, book, client_for

pytestmark = pytest.mark.django_db
PERIOD = {"date_from": str(MONDAY), "date_to": str(MONDAY)}


@pytest.fixture
def busy_day(shop, customer, clock):
    """One completed walk-in (waited 10, served 20), one cancelled booking, one still waiting."""
    shop.start()
    first = shop.walk_in(name="=HYPERLINK(1)").data["reference"]
    clock.shift(timedelta(minutes=10))
    shop.call_next()
    shop.act(first, "start")
    clock.shift(timedelta(minutes=20))
    shop.act(first, "complete")
    cancelled = book(shop, customer).data["reference"]
    client_for(customer).post(f"/api/v1/appointments/{cancelled}/cancel/")
    shop.walk_in(phone="03009998888")
    return shop


def test_report_figures(busy_day):
    data = client_for(busy_day.owner).get(busy_day.url("reports/"), PERIOD).data
    assert data["totals"] == {
        "total": 3,
        "booked": 1,
        "walk_in": 2,
        "completed": 1,
        "cancelled": 1,
        "no_show": 0,
        "completion_rate": 50.0,
        "average_wait_minutes": 10.0,
        "average_service_minutes": 20.0,
    }
    assert [(row["hour"], row["total"]) for row in data["by_hour"]] == [(10, 2)]
    # The demo showed more completed visits per person than in total.
    assert sum(row["completed"] for row in data["by_professional"]) == 1


def test_report_period_is_checked(shop):
    owner = client_for(shop.owner)
    assert owner.get(shop.url("reports/")).status_code == 400
    period = {"date_from": "2020-01-01", "date_to": "2027-01-01"}
    assert owner.get(shop.url("reports/"), period).status_code == 400


def test_csv_export(busy_day, customer):
    response = client_for(busy_day.owner).get(busy_day.url("reports/export/"), PERIOD)
    text = b"".join(response.streaming_content).decode()
    assert response["Content-Type"].startswith("text/csv")
    assert len(text.strip().splitlines()) == 4
    for private in (customer.full_name, "0300", "HYPERLINK"):
        assert private not in text


def test_csv_accept_header(shop):
    response = client_for(shop.owner).get(
        shop.url("reports/export/"), PERIOD, headers={"accept": "text/csv"}
    )
    assert response.status_code == 200


@pytest.mark.parametrize("value", ["=1+1", "+1", "-1", "@x", " =1", "\t=1"])
def test_formulas_are_neutralized(value):
    assert safe_cell(value) == f"'{value}"


def test_dashboard(busy_day, customer):
    book(busy_day, customer, at(16))
    data = client_for(busy_day.reception).get(busy_day.url("dashboard/"), {"range": "7d"}).data
    assert len(data["by_day"]) == 7
    assert data["live"]["waiting_count"] == 1
    assert len(data["upcoming"]) == 1
    assert [row["on_duty"] for row in data["professionals"]] == [True, True]
    assert data["recent_activity"]


def test_activity_log_filters(busy_day):
    owner, url = client_for(busy_day.owner), busy_day.url("activity/")
    assert owner.get(url, {"action": "called"}).data["count"] == 1
    assert owner.get(url, {"actor": "remy"}).data["count"] > 0
    assert owner.get(url, {"date_from": str(MONDAY + timedelta(days=1))}).data["count"] == 0
    assert owner.get(url, {"date_from": "nonsense"}).status_code == 400
