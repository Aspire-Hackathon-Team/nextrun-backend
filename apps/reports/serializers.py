from datetime import timedelta

from rest_framework import serializers

from apps.appointments.serializers import ManagedAppointmentSerializer
from apps.audit.models import ActivityLog

MAX_DAYS = 366


class PeriodSerializer(serializers.Serializer):
    date_from = serializers.DateField()
    date_to = serializers.DateField()

    def validate(self, attrs):
        if attrs["date_to"] < attrs["date_from"]:
            raise serializers.ValidationError({"date_to": ["Must not be before date_from."]})
        if attrs["date_to"] - attrs["date_from"] >= timedelta(days=MAX_DAYS):
            raise serializers.ValidationError({"date_to": [f"At most {MAX_DAYS} days."]})
        return attrs


class TotalsSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    booked = serializers.IntegerField()
    walk_in = serializers.IntegerField()
    completed = serializers.IntegerField()
    cancelled = serializers.IntegerField()
    no_show = serializers.IntegerField()
    completion_rate = serializers.FloatField(
        allow_null=True, help_text="Percent of ended visits that were completed."
    )
    average_wait_minutes = serializers.FloatField(allow_null=True)
    average_service_minutes = serializers.FloatField(allow_null=True)


class DaySerializer(serializers.Serializer):
    date = serializers.DateField()
    total = serializers.IntegerField()
    booked = serializers.IntegerField()
    walk_in = serializers.IntegerField()
    completed = serializers.IntegerField()
    cancelled = serializers.IntegerField()


class HourSerializer(serializers.Serializer):
    hour = serializers.IntegerField()
    total = serializers.IntegerField()
    booked = serializers.IntegerField()
    walk_in = serializers.IntegerField()
    average_wait_minutes = serializers.FloatField(allow_null=True)


class ProfessionalReportSerializer(serializers.Serializer):
    professional_id = serializers.IntegerField()
    name = serializers.CharField()
    total = serializers.IntegerField()
    completed = serializers.IntegerField()
    average_wait_minutes = serializers.FloatField(allow_null=True)
    average_service_minutes = serializers.FloatField(allow_null=True)


class ReportSerializer(PeriodSerializer):
    totals = TotalsSerializer()
    by_day = DaySerializer(many=True)
    by_hour = HourSerializer(many=True)
    by_professional = ProfessionalReportSerializer(many=True)


class ActivitySerializer(serializers.ModelSerializer):
    class Meta:
        model = ActivityLog
        fields = ["id", "action", "message", "reason", "actor_name", "created_at"]


class AvailabilitySerializer(serializers.Serializer):
    professional_id = serializers.IntegerField()
    name = serializers.CharField()
    title = serializers.CharField()
    shifts = serializers.ListField(child=serializers.CharField())
    on_duty = serializers.BooleanField()
    current_token = serializers.CharField(allow_null=True)


class DashboardSerializer(ReportSerializer):
    live = serializers.DictField()
    upcoming = ManagedAppointmentSerializer(many=True)
    professionals = AvailabilitySerializer(many=True)
    recent_activity = ActivitySerializer(many=True)
