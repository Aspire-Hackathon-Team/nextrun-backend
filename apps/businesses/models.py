import zoneinfo

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from apps.common.models import TimeStampedModel, Weekday


def validate_timezone(value):
    if value not in zoneinfo.available_timezones():
        raise ValidationError("Enter a valid time zone, for example Asia/Karachi.")


class Role(models.TextChoices):
    OWNER = "OWNER", "Owner"
    RECEPTION = "RECEPTION", "Reception"
    STAFF = "STAFF", "Staff"


class Category(models.Model):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(unique=True)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class Business(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Waiting for approval"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        SUSPENDED = "SUSPENDED", "Suspended"

    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=170, unique=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="businesses")
    specialty = models.CharField(max_length=100, blank=True)
    description = models.TextField(max_length=3000, blank=True)
    phone = models.CharField(max_length=20)
    email = models.EmailField()
    neighborhood = models.CharField(max_length=100, blank=True)
    city = models.CharField(max_length=100)
    address = models.CharField(max_length=250)
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[MinValueValidator(-90), MaxValueValidator(90)],
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[MinValueValidator(-180), MaxValueValidator(180)],
    )
    photo = models.ImageField(upload_to="businesses/", blank=True)
    timezone = models.CharField(max_length=50, validators=[validate_timezone])
    currency = models.CharField(
        max_length=3, validators=[RegexValidator(r"^[A-Z]{3}$", "Use a code such as USD or PKR.")]
    )
    token_prefix = models.CharField(
        max_length=4,
        unique=True,
        validators=[RegexValidator(r"^[A-Z]{1,4}$", "Use 1 to 4 capital letters.")],
        error_messages={"unique": "Another business already uses this token prefix."},
        help_text="Shown in tokens, for example H in H-109.",
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    status_reason = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "businesses"
        indexes = [
            models.Index(fields=["status", "category"]),
            models.Index(fields=["status", "city", "neighborhood"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(latitude__isnull=True, longitude__isnull=True)
                | Q(latitude__isnull=False, longitude__isnull=False),
                name="business_location_complete",
                violation_error_message="Give both latitude and longitude, or neither.",
            )
        ]

    def __str__(self):
        return self.name

    @property
    def tz(self) -> zoneinfo.ZoneInfo:
        return zoneinfo.ZoneInfo(self.timezone)

    def today(self, now=None):
        return (now or timezone.now()).astimezone(self.tz).date()


class BusinessSettings(models.Model):
    business = models.OneToOneField(Business, on_delete=models.CASCADE, related_name="settings")
    buffer_minutes = models.PositiveSmallIntegerField(default=3, validators=[MaxValueValidator(60)])
    auto_skip_minutes = models.PositiveSmallIntegerField(
        default=10, validators=[MinValueValidator(1), MaxValueValidator(120)]
    )
    allow_priority = models.BooleanField(default=True)
    min_lead_minutes = models.PositiveSmallIntegerField(
        default=30, validators=[MaxValueValidator(10080)]
    )
    cancel_window_hours = models.PositiveSmallIntegerField(
        default=2, validators=[MaxValueValidator(168)]
    )
    max_advance_days = models.PositiveSmallIntegerField(
        default=30, validators=[MinValueValidator(1), MaxValueValidator(365)]
    )
    allow_walk_ins = models.BooleanField(default=True)
    auto_confirm = models.BooleanField(default=True)
    approaching_tokens = models.PositiveSmallIntegerField(
        default=2, validators=[MinValueValidator(1), MaxValueValidator(20)]
    )
    sms_enabled = models.BooleanField("SMS (simulated)", default=False)
    whatsapp_enabled = models.BooleanField("WhatsApp (simulated)", default=False)

    class Meta:
        verbose_name_plural = "business settings"

    def __str__(self):
        return f"Settings for {self.business}"


class Membership(TimeStampedModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="memberships"
    )
    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=10, choices=Role.choices)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(fields=["user", "business"], name="one_membership_per_business")
        ]

    def __str__(self):
        return f"{self.user} - {self.get_role_display()} at {self.business}"


class Invitation(TimeStampedModel):
    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="invitations")
    email = models.EmailField()
    role = models.CharField(max_length=10, choices=Role.choices)
    professional = models.ForeignKey(
        "services.Professional", on_delete=models.CASCADE, null=True, blank=True, related_name="+"
    )
    token_hash = models.CharField(max_length=64, unique=True)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["business", "email"],
                condition=Q(accepted_at__isnull=True),
                name="one_open_invitation",
            )
        ]

    def __str__(self):
        return f"{self.email} to {self.business}"


class OpeningHours(models.Model):
    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="opening_hours")
    weekday = models.PositiveSmallIntegerField(choices=Weekday.choices)
    opens_at = models.TimeField()
    closes_at = models.TimeField()

    class Meta:
        ordering = ["weekday"]
        verbose_name_plural = "opening hours"
        constraints = [
            models.UniqueConstraint(fields=["business", "weekday"], name="one_opening_per_weekday"),
            models.CheckConstraint(
                condition=Q(closes_at__gt=F("opens_at")),
                name="opening_hours_order",
                violation_error_message="Closing time must be later than opening time.",
            ),
        ]

    def __str__(self):
        return f"{self.get_weekday_display()} {self.opens_at:%H:%M}-{self.closes_at:%H:%M}"


class Break(models.Model):
    """A regular pause. No professional = everyone; no weekday = every day."""

    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="breaks")
    professional = models.ForeignKey(
        "services.Professional",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="breaks",
    )
    weekday = models.PositiveSmallIntegerField(choices=Weekday.choices, null=True, blank=True)
    starts_at = models.TimeField()
    ends_at = models.TimeField()
    label = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["starts_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")),
                name="break_order",
                violation_error_message="The end must be later than the start.",
            )
        ]

    def __str__(self):
        return f"{self.label or 'Break'} {self.starts_at:%H:%M}-{self.ends_at:%H:%M}"


class Closure(models.Model):
    """Holiday or leave. No professional = the whole business is closed."""

    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="closures")
    professional = models.ForeignKey(
        "services.Professional",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="closures",
    )
    starts_on = models.DateField()
    ends_on = models.DateField()
    reason = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ["starts_on"]
        indexes = [models.Index(fields=["business", "starts_on", "ends_on"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_on__gte=F("starts_on")),
                name="closure_order",
                violation_error_message="The last day cannot be before the first day.",
            )
        ]

    def __str__(self):
        return f"{self.reason or 'Closed'} {self.starts_on} to {self.ends_on}"


class SavedBusiness(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_businesses"
    )
    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="saved_by")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["user", "business"], name="save_business_once")
        ]

    def __str__(self):
        return f"{self.user} saved {self.business}"


class Review(TimeStampedModel):
    appointment = models.OneToOneField(
        "appointments.Appointment", on_delete=models.PROTECT, related_name="review"
    )
    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="reviews")
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(rating__range=(1, 5)), name="review_rating_range")
        ]

    def __str__(self):
        return f"{self.rating}/5 for {self.business}"
