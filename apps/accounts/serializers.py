from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from apps.businesses.models import Membership
from apps.common.serializers import PhoneField

from .models import User


class MembershipSummarySerializer(serializers.ModelSerializer):
    business = serializers.SlugRelatedField(slug_field="slug", read_only=True)
    business_name = serializers.CharField(source="business.name")
    business_status = serializers.CharField(source="business.status")
    timezone = serializers.CharField(source="business.timezone")
    currency = serializers.CharField(source="business.currency")

    class Meta:
        model = Membership
        fields = ["business", "business_name", "business_status", "role", "timezone", "currency"]


class UserSerializer(serializers.ModelSerializer):
    phone = PhoneField(required=False, allow_blank=True)
    email_verified = serializers.SerializerMethodField()
    memberships = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "email_verified",
            "full_name",
            "phone",
            "notify_email",
            "notify_sms",
            "notify_whatsapp",
            "memberships",
        ]
        read_only_fields = ["email"]

    def get_email_verified(self, user) -> bool:
        return user.email_verified_at is not None

    def get_memberships(self, user) -> MembershipSummarySerializer(many=True):
        rows = user.memberships.filter(is_active=True).select_related("business")
        return MembershipSummarySerializer(rows, many=True).data


class RegisterSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    phone = PhoneField(required=False, allow_blank=True, default="")
    password = serializers.CharField(write_only=True, max_length=128)

    def validate(self, attrs):
        user = User(email=attrs["email"], full_name=attrs["full_name"])
        check_password_rules(attrs["password"], user, "password")
        return attrs


def check_password_rules(password, user, field):
    from django.core.exceptions import ValidationError

    try:
        validate_password(password, user)
    except ValidationError as error:
        raise serializers.ValidationError({field: error.messages}) from error


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, max_length=128)


class RefreshSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class TokenPairSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()


class LoginResponseSerializer(TokenPairSerializer):
    user = UserSerializer()


class TokenSerializer(serializers.Serializer):
    token = serializers.CharField()


class EmailSerializer(serializers.Serializer):
    email = serializers.EmailField()


class ResetPasswordSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(write_only=True, max_length=128)


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True, max_length=128)
    new_password = serializers.CharField(write_only=True, max_length=128)


class ChangeEmailSerializer(serializers.Serializer):
    new_email = serializers.EmailField()
    password = serializers.CharField(write_only=True, max_length=128)
