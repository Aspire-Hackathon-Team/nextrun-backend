import itertools

from django.db import transaction
from rest_framework import serializers

from apps.common.serializers import BusinessModelSerializer, BusinessRelatedField

from .models import Professional, Service, ServiceType, Shift


class ServiceSerializer(BusinessModelSerializer):
    service_type = serializers.PrimaryKeyRelatedField(
        queryset=ServiceType.objects.filter(is_active=True)
    )
    service_type_name = serializers.CharField(source="service_type.name", read_only=True)
    professional_ids = BusinessRelatedField(
        source="professionals", queryset=Professional.objects.all(), many=True, required=False
    )

    class Meta:
        model = Service
        fields = [
            "id",
            "name",
            "description",
            "service_type",
            "service_type_name",
            "duration_minutes",
            "price",
            "is_active",
            "professional_ids",
        ]

    def validate_service_type(self, value):
        if value.category_id != self.context["business"].category_id:
            raise serializers.ValidationError("This type belongs to another category.")
        return value

    @transaction.atomic
    def create(self, validated_data):
        professionals = validated_data.pop("professionals", [])
        service = super().create(validated_data)
        service.professionals.set(professionals)
        return service

    @transaction.atomic
    def update(self, instance, validated_data):
        professionals = validated_data.pop("professionals", None)
        instance = super().update(instance, validated_data)
        if professionals is not None:
            instance.professionals.set(professionals)
        return instance


class ShiftSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shift
        fields = ["weekday", "starts_at", "ends_at"]

    def validate(self, attrs):
        if attrs["ends_at"] <= attrs["starts_at"]:
            raise serializers.ValidationError({"ends_at": ["The end must be after the start."]})
        return attrs


class ProfessionalSerializer(BusinessModelSerializer):
    service_ids = BusinessRelatedField(
        source="services", queryset=Service.objects.all(), many=True, required=False
    )
    shifts = ShiftSerializer(many=True, required=False)
    login_email = serializers.SerializerMethodField()

    class Meta:
        model = Professional
        fields = [
            "id",
            "display_name",
            "title",
            "is_active",
            "service_ids",
            "shifts",
            "login_email",
        ]

    def get_login_email(self, professional) -> str | None:
        return professional.user.email if professional.user_id else None

    def validate_shifts(self, shifts):
        ordered = sorted(shifts, key=lambda item: (item["weekday"], item["starts_at"]))
        for first, second in itertools.pairwise(ordered):
            if first["weekday"] == second["weekday"] and second["starts_at"] < first["ends_at"]:
                raise serializers.ValidationError("Shifts on the same day must not overlap.")
        return shifts

    @transaction.atomic
    def create(self, validated_data):
        shifts = validated_data.pop("shifts", [])
        professional = super().create(validated_data)
        self._save_shifts(professional, shifts)
        return professional

    @transaction.atomic
    def update(self, instance, validated_data):
        shifts = validated_data.pop("shifts", None)
        instance = super().update(instance, validated_data)
        if shifts is not None:
            instance.shifts.all().delete()
            self._save_shifts(instance, shifts)
            # Forget rows loaded before the change.
            instance._prefetched_objects_cache = {}
        return instance

    def _save_shifts(self, professional, shifts):
        Shift.objects.bulk_create(Shift(professional=professional, **row) for row in shifts)
