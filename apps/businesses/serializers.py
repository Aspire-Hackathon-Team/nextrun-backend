from django.utils.text import slugify
from drf_spectacular.utils import extend_schema_field, inline_serializer
from rest_framework import serializers

from apps.common.serializers import BusinessModelSerializer, BusinessRelatedField, PhoneField
from apps.services.models import Professional, Service, ServiceType

from .models import (
    Break,
    Business,
    BusinessSettings,
    Category,
    Closure,
    Invitation,
    Membership,
    OpeningHours,
    Role,
)


class ServiceTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ServiceType
        fields = ["id", "name"]


class CategorySerializer(serializers.ModelSerializer):
    business_count = serializers.IntegerField(read_only=True)
    service_types = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = ["name", "slug", "business_count", "service_types"]

    def get_service_types(self, category) -> ServiceTypeSerializer(many=True):
        active = [item for item in category.service_types.all() if item.is_active]
        return ServiceTypeSerializer(active, many=True).data


class WaitSerializer(serializers.Serializer):
    """Approximate range in minutes. Never a promise."""

    min_minutes = serializers.IntegerField()
    max_minutes = serializers.IntegerField()


class LiveSummarySerializer(serializers.Serializer):
    is_open = serializers.BooleanField()
    queue_state = serializers.CharField()
    waiting_count = serializers.IntegerField()
    serving_tokens = serializers.ListField(child=serializers.CharField())
    wait = WaitSerializer(allow_null=True)


class BusinessCardSerializer(serializers.ModelSerializer):
    category = serializers.SlugRelatedField(slug_field="slug", read_only=True)
    rating = serializers.SerializerMethodField()
    rating_count = serializers.IntegerField(read_only=True, default=0)
    live = serializers.SerializerMethodField()

    class Meta:
        model = Business
        fields = [
            "slug",
            "name",
            "category",
            "specialty",
            "neighborhood",
            "city",
            "photo",
            "rating",
            "rating_count",
            "live",
        ]

    def get_rating(self, business) -> float | None:
        """Null means no ratings yet: show the business as "New"."""
        value = getattr(business, "rating_average", None)
        return round(float(value), 1) if value is not None else None

    @extend_schema_field(LiveSummarySerializer)
    def get_live(self, business):
        return self.context["live"][business.pk]


class OpeningHoursSerializer(serializers.ModelSerializer):
    class Meta:
        model = OpeningHours
        fields = ["weekday", "opens_at", "closes_at"]

    def validate(self, attrs):
        if attrs["closes_at"] <= attrs["opens_at"]:
            raise serializers.ValidationError(
                {"closes_at": ["Closing time must be later than opening time."]}
            )
        return attrs


class PublicServiceSerializer(serializers.ModelSerializer):
    service_type = serializers.CharField(source="service_type.name")

    class Meta:
        model = Service
        fields = ["id", "name", "description", "service_type", "duration_minutes", "price"]


class PublicShiftSerializer(serializers.Serializer):
    weekday = serializers.IntegerField()
    starts_at = serializers.TimeField()
    ends_at = serializers.TimeField()


class PublicProfessionalSerializer(serializers.ModelSerializer):
    service_ids = serializers.PrimaryKeyRelatedField(source="services", many=True, read_only=True)
    shifts = PublicShiftSerializer(many=True)

    class Meta:
        model = Professional
        fields = ["id", "display_name", "title", "service_ids", "shifts"]


class BookingRulesSerializer(serializers.ModelSerializer):
    class Meta:
        model = BusinessSettings
        fields = ["min_lead_minutes", "max_advance_days", "cancel_window_hours", "auto_confirm"]


class BusinessDetailSerializer(BusinessCardSerializer):
    opening_hours = OpeningHoursSerializer(many=True)
    services = serializers.SerializerMethodField()
    professionals = serializers.SerializerMethodField()
    booking_rules = BookingRulesSerializer(source="settings")

    class Meta(BusinessCardSerializer.Meta):
        fields = [
            *BusinessCardSerializer.Meta.fields,
            "description",
            "phone",
            "email",
            "address",
            "latitude",
            "longitude",
            "timezone",
            "currency",
            "opening_hours",
            "services",
            "professionals",
            "booking_rules",
        ]

    def get_services(self, business) -> PublicServiceSerializer(many=True):
        rows = business.services.filter(is_active=True).select_related("service_type")
        return PublicServiceSerializer(rows, many=True).data

    def get_professionals(self, business) -> PublicProfessionalSerializer(many=True):
        rows = business.professionals.filter(is_active=True).prefetch_related("services", "shifts")
        return PublicProfessionalSerializer(rows, many=True).data


class BusinessProfileSerializer(serializers.ModelSerializer):
    """The owner's view. Status is read-only: only the Super Admin changes it."""

    category = serializers.SlugRelatedField(
        slug_field="slug", queryset=Category.objects.filter(is_active=True)
    )
    phone = PhoneField()

    class Meta:
        model = Business
        fields = [
            "slug",
            "name",
            "category",
            "specialty",
            "description",
            "phone",
            "email",
            "neighborhood",
            "city",
            "address",
            "latitude",
            "longitude",
            "photo",
            "timezone",
            "currency",
            "token_prefix",
            "status",
            "status_reason",
            "created_at",
        ]
        read_only_fields = ["slug", "photo", "status", "status_reason", "created_at"]

    def validate(self, attrs):
        def current(name):
            return attrs.get(name, getattr(self.instance, name, None))

        if (current("latitude") is None) != (current("longitude") is None):
            raise serializers.ValidationError(
                {"latitude": ["Give both latitude and longitude, or neither."]}
            )
        return attrs


class PhotoSerializer(serializers.Serializer):
    file = serializers.ImageField(write_only=True)


class BreakSerializer(BusinessModelSerializer):
    professional = BusinessRelatedField(
        queryset=Professional.objects.all(), allow_null=True, required=False
    )

    class Meta:
        model = Break
        fields = ["id", "professional", "weekday", "starts_at", "ends_at", "label"]


class ClosureSerializer(BusinessModelSerializer):
    professional = BusinessRelatedField(
        queryset=Professional.objects.all(), allow_null=True, required=False
    )
    affected_bookings = serializers.SerializerMethodField(
        help_text="References of bookings in this period. They are not cancelled automatically."
    )

    class Meta:
        model = Closure
        fields = ["id", "professional", "starts_on", "ends_on", "reason", "affected_bookings"]

    def get_affected_bookings(self, closure) -> list[str]:
        if not self.context.get("show_affected"):
            return []
        from apps.appointments.models import Appointment

        rows = Appointment.objects.filter(
            business=closure.business,
            starts_at__isnull=False,
            status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED],
            queue_day__date__range=(closure.starts_on, closure.ends_on),
        )
        if closure.professional_id:
            rows = rows.filter(professional_id=closure.professional_id)
        return list(rows.order_by("starts_at").values_list("reference", flat=True))


class SettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = BusinessSettings
        exclude = ["id", "business"]


class MemberSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True)
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    professional = BusinessRelatedField(
        queryset=Professional.objects.all(),
        allow_null=True,
        required=False,
        write_only=True,
        help_text="Link this login to a professional, so they can run their own line.",
    )
    professional_id = serializers.SerializerMethodField()

    class Meta:
        model = Membership
        fields = [
            "id",
            "email",
            "full_name",
            "role",
            "is_active",
            "professional",
            "professional_id",
        ]

    def get_professional_id(self, member) -> int | None:
        links = self.context.get("professional_by_user")
        if links is None:
            links = dict(
                Professional.objects.filter(business=member.business, user=member.user).values_list(
                    "user_id", "id"
                )
            )
        return links.get(member.user_id)


class InvitationSerializer(serializers.ModelSerializer):
    role = serializers.ChoiceField(choices=Role.choices)
    professional = BusinessRelatedField(
        queryset=Professional.objects.all(), allow_null=True, required=False
    )
    invitation_url = serializers.CharField(
        read_only=True, default=None, help_text="Shown only once, when the invitation is created."
    )

    class Meta:
        model = Invitation
        fields = [
            "id",
            "email",
            "role",
            "professional",
            "expires_at",
            "accepted_at",
            "invitation_url",
        ]
        read_only_fields = ["expires_at", "accepted_at"]


def unique_slug(name) -> str:
    base = slugify(name)[:150] or "business"
    slug, number = base, 2
    # "neighborhoods" is already an address under /businesses/.
    while slug == "neighborhoods" or Business.objects.filter(slug=slug).exists():
        slug, number = f"{base}-{number}", number + 1
    return slug


SlotSerializer = inline_serializer(
    "Slot",
    {
        "starts_at": serializers.DateTimeField(),
        "ends_at": serializers.DateTimeField(),
        "available": serializers.BooleanField(),
        "reason": serializers.ChoiceField(
            choices=["", "PASSED", "BOOKED", "BREAK", "TOO_SOON"], allow_blank=True
        ),
    },
)


class DaySlotsSerializer(serializers.Serializer):
    date = serializers.DateField()
    timezone = serializers.CharField()
    closed_reason = serializers.CharField(allow_blank=True)
    available_count = serializers.IntegerField()
    slots = serializers.ListField(child=SlotSerializer)
