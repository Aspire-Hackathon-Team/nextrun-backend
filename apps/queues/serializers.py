from rest_framework import serializers

from apps.appointments.models import Appointment
from apps.appointments.serializers import ManagedAppointmentSerializer, ProfessionalRefSerializer
from apps.businesses.serializers import WaitSerializer
from apps.common.serializers import BusinessRelatedField
from apps.services.models import Professional

from .models import QueueDay


class QueueStateSerializer(serializers.ModelSerializer):
    class Meta:
        model = QueueDay
        fields = [
            "date",
            "state",
            "delay_minutes",
            "delay_message",
            "delay_posted_at",
            "opened_at",
            "closed_at",
        ]


class QueueVisitSerializer(ManagedAppointmentSerializer):
    people_ahead = serializers.IntegerField(allow_null=True)
    wait = WaitSerializer(allow_null=True)

    class Meta(ManagedAppointmentSerializer.Meta):
        fields = [*ManagedAppointmentSerializer.Meta.fields, "people_ahead", "wait"]


class QueueCountsSerializer(serializers.Serializer):
    waiting = serializers.IntegerField()
    waiting_booked = serializers.IntegerField()
    waiting_walk_in = serializers.IntegerField()
    expected = serializers.IntegerField(help_text="Booked for today but not checked in yet.")
    completed = serializers.IntegerField()
    skipped = serializers.IntegerField(help_text="Can be recalled.")
    no_show = serializers.IntegerField()


class LineSerializer(serializers.Serializer):
    professional = ProfessionalRefSerializer()
    waiting = serializers.IntegerField()
    next_wait = WaitSerializer(help_text="Wait for someone joining this line now.")


class BoardSerializer(serializers.Serializer):
    queue = QueueStateSerializer()
    counts = QueueCountsSerializer()
    lines = LineSerializer(many=True)
    current = QueueVisitSerializer(many=True, help_text="Called or in service.")
    waiting = QueueVisitSerializer(many=True)
    skipped = QueueVisitSerializer(many=True)
    expected = QueueVisitSerializer(many=True)


class CallNextSerializer(serializers.Serializer):
    professional = BusinessRelatedField(queryset=Professional.objects.filter(is_active=True))


class CheckInSerializer(serializers.Serializer):
    secret = serializers.CharField(
        required=False, help_text="From the QR code. A full tracking link also works."
    )
    reference = serializers.CharField(required=False)

    def validate(self, attrs):
        if bool(attrs.get("secret")) == bool(attrs.get("reference")):
            raise serializers.ValidationError("Send either secret or reference.")
        return attrs


class DelaySerializer(serializers.Serializer):
    minutes = serializers.IntegerField(min_value=0, max_value=480, help_text="0 clears the delay.")
    message = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class PrioritySerializer(serializers.Serializer):
    is_priority = serializers.BooleanField()
    reason = serializers.CharField(max_length=200)


class TransferSerializer(serializers.Serializer):
    professional = BusinessRelatedField(queryset=Professional.objects.filter(is_active=True))
    reason = serializers.CharField(max_length=200)


# --- Public tracking -----------------------------------------------------------------------


class TokenLookupSerializer(serializers.Serializer):
    """Deliberately anonymous: no name, service, professional or contact details."""

    token = serializers.CharField()
    business = serializers.CharField()
    business_slug = serializers.CharField()
    status = serializers.ChoiceField(choices=Appointment.Status.choices)
    queue_state = serializers.ChoiceField(choices=QueueDay.State.choices)
    serving_token = serializers.CharField(allow_null=True)
    people_ahead = serializers.IntegerField(allow_null=True)
    wait = WaitSerializer(allow_null=True)


class SnapshotItemSerializer(serializers.Serializer):
    position = serializers.IntegerField()
    is_you = serializers.BooleanField()
    is_priority = serializers.BooleanField()
    status = serializers.CharField()


class TrackedBusinessSerializer(serializers.Serializer):
    slug = serializers.CharField()
    name = serializers.CharField()
    address = serializers.CharField()
    city = serializers.CharField()
    phone = serializers.CharField()
    timezone = serializers.CharField()


class PreferencesSerializer(serializers.ModelSerializer):
    """SMS and WhatsApp choices are stored, but those messages are only simulated."""

    simulated_channels = serializers.SerializerMethodField()

    class Meta:
        model = Appointment
        fields = ["notify_email", "notify_sms", "notify_whatsapp", "simulated_channels"]

    def get_simulated_channels(self, visit) -> list[str]:
        return ["sms", "whatsapp"]


class VisitDetailsSerializer(serializers.Serializer):
    reference = serializers.CharField()
    source = serializers.CharField()
    customer_name = serializers.CharField()
    phone = serializers.CharField()
    service = serializers.CharField()
    professional = serializers.CharField()
    starts_at = serializers.DateTimeField(allow_null=True)


class TrackerSerializer(TokenLookupSerializer):
    date = serializers.DateField()
    stage = serializers.ChoiceField(
        choices=["BOOKED", "WAITING", "CALLED", "SERVING", "COMPLETE", "ENDED"]
    )
    progress = serializers.IntegerField(help_text="0 to 100")
    delay_minutes = serializers.IntegerField()
    delay_message = serializers.CharField(allow_blank=True)
    visit = VisitDetailsSerializer(
        allow_null=True, help_text="Null once the visit ended more than 24 hours ago."
    )
    location = TrackedBusinessSerializer()
    snapshot = SnapshotItemSerializer(many=True)
    preferences = PreferencesSerializer(allow_null=True)
    updated_at = serializers.DateTimeField()
