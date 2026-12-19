from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q

from apps.businesses.models import Business, Category
from apps.common.models import TimeStampedModel, Weekday


class ServiceType(models.Model):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="service_types")
    name = models.CharField(max_length=80)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["category", "name"], name="service_type_unique")
        ]

    def __str__(self):
        return self.name


class Service(TimeStampedModel):
    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="services")
    service_type = models.ForeignKey(ServiceType, on_delete=models.PROTECT, related_name="services")
    name = models.CharField(max_length=120)
    description = models.TextField(max_length=1000, blank=True)
    duration_minutes = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(5), MaxValueValidator(480)]
    )
    price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)]
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        indexes = [models.Index(fields=["business", "is_active"])]
        constraints = [
            models.UniqueConstraint(fields=["business", "name"], name="service_name_unique"),
            models.CheckConstraint(
                condition=Q(duration_minutes__range=(5, 480)), name="service_duration_range"
            ),
            models.CheckConstraint(
                condition=Q(price__isnull=True) | Q(price__gte=0), name="service_price_positive"
            ),
        ]

    def __str__(self):
        return self.name


class Professional(TimeStampedModel):
    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="professionals")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="professional_profiles",
    )
    display_name = models.CharField(max_length=150)
    title = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)
    services = models.ManyToManyField(Service, related_name="professionals", blank=True)

    class Meta:
        ordering = ["display_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["business", "user"],
                condition=Q(user__isnull=False),
                name="one_professional_per_login",
            )
        ]

    def __str__(self):
        return self.display_name


class Shift(models.Model):
    professional = models.ForeignKey(Professional, on_delete=models.CASCADE, related_name="shifts")
    weekday = models.PositiveSmallIntegerField(choices=Weekday.choices)
    starts_at = models.TimeField()
    ends_at = models.TimeField()

    class Meta:
        ordering = ["weekday", "starts_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["professional", "weekday", "starts_at"], name="shift_unique"
            ),
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")),
                name="shift_order",
                violation_error_message="The end must be later than the start.",
            ),
        ]

    def __str__(self):
        return f"{self.get_weekday_display()} {self.starts_at:%H:%M}-{self.ends_at:%H:%M}"
