from datetime import timedelta

import pytest
from django.core.management import call_command
from django.db.models import F

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.businesses.models import Business
from apps.common import sample_data
from apps.common.sample_data import BUSINESSES
from apps.queues.models import QueueDay

from .conftest import at, client_for

pytestmark = pytest.mark.django_db
Status = Appointment.Status


def test_sample_data_is_complete_and_believable(time_machine, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.DEBUG = True  # photos are only added where they can be shown
    time_machine.move_to(at(16))
    call_command("load_sample_data", password="Sample-pass-123", days=4)

    assert Business.objects.filter(status="APPROVED").count() == len(BUSINESSES)
    done = Appointment.objects.filter(status=Status.COMPLETED)
    assert done.count() > 300
    assert not done.filter(called_at__lt=F("queue_at")).exists()
    assert not done.filter(finished_at__lte=F("service_started_at")).exists()
    assert Appointment.objects.filter(status=Status.IN_SERVICE).exists()
    assert Appointment.objects.filter(status=Status.CHECKED_IN).exists()
    assert Appointment.objects.filter(status=Status.CONFIRMED).exists()

    for business in Business.objects.all():
        owner = User.objects.get(memberships__business=business, memberships__role="OWNER")
        url = f"/api/v1/manage/{business.slug}/"
        totals = client_for(owner).get(f"{url}dashboard/?range=30d").data["totals"]
        assert 60 < totals["completion_rate"] < 100
        assert 3 < totals["average_wait_minutes"] < 45
        card = client_for().get(f"/api/v1/businesses/{business.slug}/").data
        assert 4 < card["rating"] <= 5

    # Another day: only that day's queues are added.
    time_machine.move_to(at(16) + timedelta(days=1))
    call_command("load_sample_data")
    assert Business.objects.count() == len(BUSINESSES)
    assert QueueDay.objects.filter(state="OPEN").count() >= 9
    assert Business.objects.filter(photo="").count() == 0

    # Everything can be removed again, and nothing else is touched.
    other = User.objects.create_user("real@company.com", "Real-pass-123", full_name="Real Person")
    call_command("load_sample_data", remove=True)
    assert not Business.objects.exists()
    assert not Appointment.objects.exists()
    assert list(User.objects.all()) == [other]


def test_missing_parts_are_added(time_machine, monkeypatch):
    time_machine.move_to(at(16))
    monkeypatch.setattr(sample_data, "BUSINESSES", BUSINESSES[:1])
    call_command("load_sample_data", days=1)
    business = Business.objects.get()
    person = business.professionals.get(display_name=BUSINESSES[0]["staff"][-1][0])
    visits = person.appointments.count()
    assert visits > 0
    # Added by hand, without working hours or services: must not stop the next run.
    business.professionals.create(display_name="New Colleague", title="Trainee")

    person.appointments.update(professional=business.professionals.first(), holds_slot=False)
    person.delete()
    monkeypatch.setattr(sample_data, "BUSINESSES", BUSINESSES[:2])
    time_machine.move_to(at(16) + timedelta(days=1))
    call_command("load_sample_data", days=1)
    assert Business.objects.count() == 2
    added = business.professionals.get(display_name=person.display_name)
    assert added.shifts.exists() and added.services.exists() and added.appointments.exists()


def test_photos_go_online_after_moving_the_data(db, settings, monkeypatch):
    """A dump from a local database names photos that are not on Cloudinary."""
    from apps.common.management.commands import load_sample_data as module

    sent = []
    monkeypatch.setattr(module, "set_photo", lambda business, upload: sent.append(upload.size))
    item = BUSINESSES[0]
    moved, online = Business(photo="businesses/local.jpg"), Business(photo="nexturn/abc.jpg")

    module.Command.add_photo(Business(), item)
    assert sent == []  # production without Cloudinary cannot show photos
    settings.CLOUDINARY_URL = "cloudinary://key:secret@cloud"
    for business in (moved, online, Business()):
        module.Command.add_photo(business, item)
    assert len(sent) == 2
