from rest_framework import serializers

from .messages import DEFAULT_BODIES, VARIABLES, unknown_variables
from .models import MessageTemplate, Notification, NotificationDelivery


class NotificationSerializer(serializers.ModelSerializer):
    business = serializers.CharField(source="business.name")
    reference = serializers.CharField(source="appointment.reference")

    class Meta:
        model = Notification
        fields = ["id", "event", "title", "body", "business", "reference", "created_at", "read_at"]


class DeliverySerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationDelivery
        fields = ["channel", "status", "sent_at"]


class BusinessNotificationSerializer(serializers.ModelSerializer):
    reference = serializers.CharField(source="appointment.reference")
    customer_name = serializers.CharField(source="appointment.customer_name")
    read_at = serializers.DateTimeField(source="business_read_at")
    deliveries = DeliverySerializer(many=True)

    class Meta:
        model = Notification
        fields = [
            "id",
            "event",
            "title",
            "body",
            "customer_name",
            "reference",
            "created_at",
            "read_at",
            "deliveries",
        ]


class TemplateSerializer(serializers.Serializer):
    event = serializers.CharField(read_only=True)
    label = serializers.CharField(read_only=True)
    body = serializers.CharField(max_length=500)
    is_default = serializers.BooleanField(read_only=True)
    variables = serializers.ListField(child=serializers.CharField(), read_only=True)

    def validate_body(self, value):
        if unknown := unknown_variables(value):
            names = ", ".join(f"{{{name}}}" for name in unknown)
            raise serializers.ValidationError(f"Unknown variables: {names}.")
        return value


def template_data(event, label, custom: MessageTemplate | None) -> dict:
    return {
        "event": event,
        "label": label,
        "body": custom.body if custom else DEFAULT_BODIES[event],
        "is_default": custom is None,
        "variables": list(VARIABLES),
    }
