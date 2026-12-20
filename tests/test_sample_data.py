from datetime import timedelta

import pytest
from django.core.management import call_command
from django.db.models import F

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.businesses.models import Business
from apps.queues.models import QueueDay

from .conftest import at, client_for

pytestmark = pytest.mark.django_db
Status = Appointment.Status


def test_sample_data_is_complete_and_believable(time_machine, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    time_machine.move_to(at(16))
    call_command("load_categories")
    call_command("load_sample_data", password="Sample-pass-123", days=8)

    assert Business.objects.filter(status="APPROVED").count() == 4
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
    assert Business.objects.count() == 4
    assert QueueDay.objects.filter(state="OPEN").count() >= 3
