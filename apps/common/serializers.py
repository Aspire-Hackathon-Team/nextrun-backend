import copy
import re

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers


class PhoneField(serializers.CharField):
    def __init__(self, **kwargs):
        kwargs.setdefault("max_length", 20)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if not value:
            return value
        if not re.fullmatch(r"\+?[0-9 ().\-]+", value) or len(re.sub(r"\D", "", value)) < 7:
            raise serializers.ValidationError("Please enter a valid phone number.")
        return " ".join(value.split())


class MessageSerializer(serializers.Serializer):
    message = serializers.CharField()


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class BusinessRelatedField(serializers.PrimaryKeyRelatedField):
    """Accepts only records of the business in the URL."""

    def get_queryset(self):
        business = self.context.get("business")
        queryset = super().get_queryset()
        return queryset.filter(business=business) if business else queryset.none()


class BusinessModelSerializer(serializers.ModelSerializer):
    """Runs model validation, including database rules, with the business from the URL."""

    def validate(self, attrs):
        attrs = super().validate(attrs)
        model = self.Meta.model
        columns = {field.name for field in model._meta.concrete_fields}
        plain = {key: value for key, value in attrs.items() if key in columns}
        if self.instance:
            candidate = copy.copy(self.instance)
        else:
            candidate = model(business=self.context["business"])
        for key, value in plain.items():
            setattr(candidate, key, value)
        try:
            candidate.full_clean()
        except DjangoValidationError as error:
            errors = error.message_dict
            if "__all__" in errors:
                errors["non_field_errors"] = errors.pop("__all__")
            raise serializers.ValidationError(errors) from error
        return attrs
