"""Real parallel requests against PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connection

from apps.appointments.models import Appointment

from .conftest import TOMORROW, Shop, at, book, client_for, make_user

pytestmark = pytest.mark.django_db(transaction=True)


def together(jobs):
    """Start all jobs at the same moment and return their replies."""
    barrier = Barrier(len(jobs))

    def run(job):
        try:
            barrier.wait()
            return job()
        finally:
            connection.close()

    with ThreadPoolExecutor(len(jobs)) as pool:
        return list(pool.map(run, jobs))


@pytest.fixture
def busy_shop(clock):
    return Shop("harborview", "H")


def test_two_receptionists_never_call_the_same_customer(busy_shop):
    shop = busy_shop
    shop.start()
    for number in range(4):
        assert shop.walk_in(phone=f"0300000000{number}").status_code == 201
    replies = together([shop.call_next] * 6)
    assert sorted(reply.status_code for reply in replies) == [200, 409, 409, 409, 409, 409]
    assert Appointment.objects.filter(status="CALLED").count() == 1


def test_one_slot_is_sold_once(busy_shop):
    users = [make_user(f"user{number}@example.com") for number in range(6)]
    replies = together([lambda user=user: book(busy_shop, user) for user in users])
    assert sorted(reply.status_code for reply in replies) == [201, 409, 409, 409, 409, 409]
    assert Appointment.objects.count() == 1


def test_tokens_are_unique_under_load(busy_shop):
    jobs = [lambda n=n: busy_shop.walk_in(phone=f"0300000001{n}") for n in range(8)]
    tokens = [reply.data["token"] for reply in together(jobs)]
    assert sorted(tokens) == [f"H-{number}" for number in range(101, 109)]


def test_complete_is_counted_once(busy_shop):
    shop = busy_shop
    shop.start()
    shop.walk_in()
    reference = shop.call_next().data["reference"]
    replies = together([lambda: shop.act(reference, "complete")] * 4)
    assert sorted(reply.status_code for reply in replies) == [200, 409, 409, 409]


def test_opposite_moves_do_not_block_each_other(busy_shop):
    shop = busy_shop
    one, two = make_user("one@example.com"), make_user("two@example.com")
    today = book(shop, one, at(14)).data["reference"]
    tomorrow = book(shop, two, at(14, day=TOMORROW)).data["reference"]

    def move(user, reference, when):
        return client_for(user).post(
            f"/api/v1/appointments/{reference}/reschedule/", {"starts_at": when.isoformat()}
        )

    replies = together(
        [
            lambda: move(one, today, at(15, day=TOMORROW)),
            lambda: move(two, tomorrow, at(15)),
        ]
    )
    assert [reply.status_code for reply in replies] == [200, 200]
