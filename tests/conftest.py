from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.businesses.models import Business, BusinessSettings, Category, Membership, OpeningHours
from apps.services.models import Professional, Service, ServiceType, Shift

TZ = ZoneInfo("Asia/Karachi")
MONDAY = date(2027, 1, 4)
NOW = datetime.combine(MONDAY, time(10, 0), tzinfo=TZ)


def at(hour, minute=0, day=MONDAY):
    return datetime.combine(day, time(hour, minute), tzinfo=TZ)


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()


@pytest.fixture
def clock(time_machine):
    """Time stands still at Monday 10:00 in Karachi until a test moves it."""
    time_machine.move_to(NOW.astimezone(UTC), tick=False)
    return time_machine


def make_user(email, name="Test Person", verified=True, **extra):
    user = User.objects.create_user(email, "a-Strong-pass-1", full_name=name, **extra)
    if verified:
        user.email_verified_at = datetime(2026, 1, 1, tzinfo=UTC)
        user.save()
    return user


def client_for(user=None):
    client = APIClient()
    if user:
        client.force_authenticate(user)
    return client


class Shop:
    """A business with two professionals, open Monday to Saturday 09:00-18:00."""

    def __init__(self, slug, prefix, status=Business.Status.APPROVED):
        category, _ = Category.objects.get_or_create(slug="clinics", defaults={"name": "Clinics"})
        kind, _ = ServiceType.objects.get_or_create(category=category, name="Primary Care")
        self.business = Business.objects.create(
            name=slug.title(),
            slug=slug,
            category=category,
            phone="+92 300 1234567",
            email=f"{slug}@example.com",
            city="Lahore",
            neighborhood="Gulberg",
            address="1 Road",
            timezone="Asia/Karachi",
            currency="PKR",
            token_prefix=prefix,
            status=status,
        )
        BusinessSettings.objects.create(business=self.business)
        OpeningHours.objects.bulk_create(
            OpeningHours(business=self.business, weekday=day, opens_at=time(9), closes_at=time(18))
            for day in range(6)
        )
        self.service = Service.objects.create(
            business=self.business,
            service_type=kind,
            name="Checkup",
            duration_minutes=20,
            price="1500.00",
        )
        self.owner = make_user(f"owner@{slug}.com", "Olive Owner")
        self.reception = make_user(f"desk@{slug}.com", "Remy Desk")
        self.staff = make_user(f"staff@{slug}.com", "Sam Staff")
        for user, role in (
            (self.owner, "OWNER"),
            (self.reception, "RECEPTION"),
            (self.staff, "STAFF"),
        ):
            Membership.objects.create(user=user, business=self.business, role=role)
        self.doctor = self._professional("Dr One", self.staff)
        self.other_doctor = self._professional("Dr Two")

    def _professional(self, name, user=None):
        person = Professional.objects.create(business=self.business, display_name=name, user=user)
        person.services.add(self.service)
        Shift.objects.bulk_create(
            Shift(professional=person, weekday=day, starts_at=time(9), ends_at=time(18))
            for day in range(6)
        )
        return person

    def url(self, path=""):
        return f"/api/v1/manage/{self.business.slug}/{path}"

    def walk_in(self, name="Wal Kin", phone="03001112222", client=None, **extra):
        client = client or client_for(self.reception)
        return client.post(
            self.url("queue/walk-ins/"),
            {
                "full_name": name,
                "phone": phone,
                "service": self.service.pk,
                "professional": self.doctor.pk,
                **extra,
            },
        )

    def start(self):
        response = client_for(self.reception).post(self.url("queue/start/"))
        assert response.status_code == 200, response.data

    def call_next(self, professional=None, client=None):
        client = client or client_for(self.reception)
        return client.post(
            self.url("queue/call-next/"), {"professional": (professional or self.doctor).pk}
        )

    def act(self, reference, action, data=None, client=None):
        client = client or client_for(self.reception)
        return client.post(self.url(f"queue/{reference}/{action}/"), data or {})


@pytest.fixture
def shop(db, clock):
    return Shop("harborview", "H")


@pytest.fixture
def rival(db, clock):
    return Shop("rival", "R")


@pytest.fixture
def customer(db):
    return make_user("cara@example.com", "Cara Customer", phone="03005556666")


def book(shop, user, when=None, professional=None, **extra):
    return client_for(user).post(
        "/api/v1/appointments/",
        {
            "business": shop.business.slug,
            "service": shop.service.pk,
            "professional": (professional or shop.doctor).pk,
            "starts_at": (when or at(14)).isoformat(),
            "full_name": user.full_name,
            "phone": "03005556666",
            **extra,
        },
    )


def code(response):
    return response.data["error"]["code"]


TOMORROW = MONDAY + timedelta(days=1)
SUNDAY = MONDAY + timedelta(days=6)
