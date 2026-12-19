from rest_framework import serializers

from apps.businesses.models import Business, Role
from apps.common.links import frontend_url
from apps.common.serializers import BusinessModelSerializer, BusinessRelatedField, PhoneField
from apps.services.models import Professional, Service

from .models import Appointment, BusinessCustomer
from .services import customer_can_change


class ProfessionalRefSerializer(serializers.ModelSerializer):
    class Meta:
        model = Professional
        fields = ["id", "display_name", "title"]


class BusinessRefSerializer(serializers.ModelSerializer):
    class Meta:
        model = Business
        fields = ["slug", "name", "address", "city", "phone", "timezone", "currency"]


class VisitSerializer(serializers.ModelSerializer):
    """Fields shared by the customer's and the business's view of a visit."""

    token = serializers.CharField(read_only=True)
    date = serializers.DateField(source="queue_day.date", read_only=True)
    professional = ProfessionalRefSerializer(read_only=True)
    service = serializers.SerializerMethodField()
    tracking_url = serializers.SerializerMethodField(help_text="Use this for the QR code.")

    class Meta:
        model = Appointment
        fields = [
            "reference",
            "token",
            "status",
            "source",
            "date",
            "starts_at",
            "ends_at",
            "customer_name",
            "service",
            "professional",
            "duration_minutes",
            "price",
            "notes",
            "cancel_reason",
            "tracking_url",
            "created_at",
        ]

    def get_service(self, visit) -> dict:
        return {"id": visit.service_id, "name": visit.service_name}

    def get_tracking_url(self, visit) -> str:
        return frontend_url("track", secret=visit.tracking_secret)


class MyAppointmentSerializer(VisitSerializer):
    business = BusinessRefSerializer(read_only=True)
    rating = serializers.SerializerMethodField()
    can_change = serializers.SerializerMethodField(
        help_text="Whether the customer may still cancel or reschedule."
    )
    can_rate = serializers.SerializerMethodField()

    class Meta(VisitSerializer.Meta):
        fields = [*VisitSerializer.Meta.fields, "business", "rating", "can_change", "can_rate"]

    def get_rating(self, visit) -> int | None:
        review = getattr(visit, "review", None)
        return review.rating if review else None

    def get_can_change(self, visit) -> bool:
        return customer_can_change(visit)

    def get_can_rate(self, visit) -> bool:
        return visit.status == Appointment.Status.COMPLETED


class CustomerContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = BusinessCustomer
        fields = ["id", "full_name", "phone", "email"]


class ManagedAppointmentSerializer(VisitSerializer):
    """Contact details are left out for the Staff role."""

    customer = serializers.SerializerMethodField()

    class Meta(VisitSerializer.Meta):
        fields = [
            *VisitSerializer.Meta.fields,
            "customer",
            "is_priority",
            "priority_reason",
            "checked_in_at",
            "called_at",
            "service_started_at",
            "finished_at",
        ]

    def get_customer(self, visit) -> CustomerContactSerializer(allow_null=True):
        membership = self.context.get("membership")
        if membership is None or membership.role == Role.STAFF:
            return None
        return CustomerContactSerializer(visit.customer).data

    def to_representation(self, visit):
        data = super().to_representation(visit)
        if data["customer"] is None:
            # The tracking page shows the phone number, so Staff do not get its address either.
            data["tracking_url"] = None
        return data


class BookSerializer(serializers.Serializer):
    business = serializers.SlugRelatedField(
        slug_field="slug",
        queryset=Business.objects.filter(status=Business.Status.APPROVED).select_related(
            "settings"
        ),
    )
    service = serializers.IntegerField()
    professional = serializers.IntegerField()
    starts_at = serializers.DateTimeField()
    full_name = serializers.CharField(max_length=150)
    phone = PhoneField()
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        business = attrs["business"]
        attrs["service"] = business.services.filter(pk=attrs["service"]).first()
        attrs["professional"] = business.professionals.filter(pk=attrs["professional"]).first()
        errors = {
            name: ["Not found at this business."]
            for name in ("service", "professional")
            if attrs[name] is None
        }
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class RescheduleSerializer(serializers.Serializer):
    starts_at = serializers.DateTimeField()
    professional = BusinessRelatedField(queryset=Professional.objects.all(), required=False)


class RatingSerializer(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)


class VisitPersonSerializer(serializers.Serializer):
    """The person and service part of forms used by reception."""

    customer_id = serializers.IntegerField(required=False)
    full_name = serializers.CharField(max_length=150, required=False)
    phone = PhoneField(required=False)
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    service = BusinessRelatedField(queryset=Service.objects.all())
    professional = BusinessRelatedField(queryset=Professional.objects.all())
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        customer_id = attrs.pop("customer_id", None)
        attrs["user"] = None
        if customer_id is not None:
            customer = (
                self.context["business"]
                .customers.select_related("user")
                .filter(pk=customer_id)
                .first()
            )
            if customer is None:
                raise serializers.ValidationError({"customer_id": ["Customer not found."]})
            attrs.setdefault("full_name", customer.full_name)
            attrs.setdefault("phone", customer.phone)
            attrs["user"] = customer.user
            attrs["email"] = attrs["email"] or customer.email
        errors = {}
        if not attrs.get("full_name"):
            errors["full_name"] = ["Please enter the customer's full name."]
        if not attrs.get("phone"):
            errors["phone"] = ["Please enter a valid phone number for queue updates."]
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class ReceptionBookSerializer(VisitPersonSerializer):
    starts_at = serializers.DateTimeField()


class WalkInSerializer(VisitPersonSerializer):
    is_priority = serializers.BooleanField(default=False)
    priority_reason = serializers.CharField(
        max_length=200, required=False, allow_blank=True, default=""
    )
    notify_email = serializers.BooleanField(default=True)
    notify_sms = serializers.BooleanField(default=False)
    notify_whatsapp = serializers.BooleanField(default=False)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if attrs["is_priority"] and not attrs["priority_reason"].strip():
            raise serializers.ValidationError(
                {"priority_reason": ["Please give a reason for the priority."]}
            )
        attrs["alerts"] = {
            name: attrs.pop(name) for name in ("notify_email", "notify_sms", "notify_whatsapp")
        }
        return attrs


class CustomerSerializer(BusinessModelSerializer):
    phone = PhoneField()
    has_account = serializers.SerializerMethodField()
    visit_count = serializers.IntegerField(read_only=True)
    last_visit = serializers.DateField(read_only=True, allow_null=True)

    class Meta(CustomerContactSerializer.Meta):
        fields = [
            *CustomerContactSerializer.Meta.fields,
            "notes",
            "has_account",
            "visit_count",
            "last_visit",
        ]

    def get_has_account(self, customer) -> bool:
        return customer.user_id is not None

    def validate(self, attrs):
        if self.instance and self.instance.user_id:
            errors = {
                name: ["The customer manages this in their own account."]
                for name in ("full_name", "phone", "email")
                if name in attrs and attrs[name] != getattr(self.instance, name)
            }
            if errors:
                raise serializers.ValidationError(errors)
            return attrs
        phone = attrs.get("phone", self.instance.phone if self.instance else "")
        same = self.context["business"].customers.filter(user=None, phone=phone)
        if self.instance:
            same = same.exclude(pk=self.instance.pk)
        if phone and same.exists():
            raise serializers.ValidationError(
                {"phone": ["Another customer already has this phone number."]}
            )
        return super().validate(attrs)

    def create(self, validated_data):
        return super().create({**validated_data, "business": self.context["business"]})


class CustomerDetailSerializer(CustomerSerializer):
    visits = serializers.SerializerMethodField(help_text="The 50 most recent visits.")

    class Meta(CustomerSerializer.Meta):
        fields = [*CustomerSerializer.Meta.fields, "visits"]

    def get_visits(self, customer) -> ManagedAppointmentSerializer(many=True):
        rows = customer.appointments.select_related(
            "business", "professional", "queue_day", "customer"
        )[:50]
        return ManagedAppointmentSerializer(rows, many=True, context=self.context).data
