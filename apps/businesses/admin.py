from django import forms
from django.contrib import admin
from unfold.admin import ModelAdmin, StackedInline, TabularInline
from unfold.decorators import action, display

from .models import (
    Break,
    Business,
    BusinessSettings,
    Category,
    Closure,
    Membership,
    OpeningHours,
)
from .services import review_business

Status = Business.Status


@admin.register(Category)
class CategoryAdmin(ModelAdmin):
    list_display = ["name", "slug", "is_active", "sort_order"]
    list_editable = ["is_active", "sort_order"]
    list_filter = ["is_active"]
    search_fields = ["name"]
    prepopulated_fields = {"slug": ["name"]}


class BusinessForm(forms.ModelForm):
    def clean(self):
        data = super().clean()
        if data.get("status") in (Status.REJECTED, Status.SUSPENDED) and not data.get(
            "status_reason"
        ):
            self.add_error("status_reason", "Please give the owner a reason.")
        return data


class SettingsInline(StackedInline):
    model = BusinessSettings
    can_delete = False
    tab = True


class MemberInline(TabularInline):
    model = Membership
    extra = 0
    tab = True
    autocomplete_fields = ["user"]
    fields = ["user", "role", "is_active"]


class OpeningHoursInline(TabularInline):
    model = OpeningHours
    extra = 0
    max_num = 7
    tab = True


class ProfessionalScopedInline(TabularInline):
    """Offers only this business's professionals."""

    extra = 0
    tab = True

    def get_formset(self, request, obj=None, **kwargs):
        self.parent_business = obj
        return super().get_formset(request, obj, **kwargs)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "professional":
            from apps.services.models import Professional

            kwargs["queryset"] = Professional.objects.filter(business=self.parent_business)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class BreakInline(ProfessionalScopedInline):
    model = Break


class ClosureInline(ProfessionalScopedInline):
    model = Closure


@admin.register(Business)
class BusinessAdmin(ModelAdmin):
    form = BusinessForm
    list_display = ["name", "category", "city", "status_label", "token_prefix", "created_at"]
    list_filter = ["status", "category", "city"]
    search_fields = ["name", "email", "phone", "city", "token_prefix"]
    list_select_related = ["category"]
    prepopulated_fields = {"slug": ["name"]}
    readonly_fields = ["reviewed_by", "reviewed_at", "created_at", "updated_at"]
    inlines = [SettingsInline, OpeningHoursInline, BreakInline, ClosureInline, MemberInline]
    actions = ["approve"]
    fieldsets = [
        ("Review", {"fields": ["status", "status_reason", "reviewed_by", "reviewed_at"]}),
        (
            "Profile",
            {"fields": ["name", "slug", "category", "specialty", "description", "photo"]},
        ),
        (
            "Contact and location",
            {
                "fields": [
                    "phone",
                    "email",
                    "neighborhood",
                    "city",
                    "address",
                    "latitude",
                    "longitude",
                ]
            },
        ),
        ("Regional", {"fields": ["timezone", "currency", "token_prefix"]}),
        ("History", {"fields": ["created_at", "updated_at"]}),
    ]

    @display(
        description="Status",
        ordering="status",
        label={
            Status.PENDING: "warning",
            Status.APPROVED: "success",
            Status.REJECTED: "danger",
            Status.SUSPENDED: "danger",
        },
    )
    def status_label(self, business):
        return business.status, business.get_status_display()

    @action(description="Approve selected businesses")
    def approve(self, request, queryset):
        businesses = list(queryset.exclude(status=Status.APPROVED))
        for business in businesses:
            review_business(business, request.user, Status.APPROVED)
        self.message_user(request, f"{len(businesses)} business(es) approved.")

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if "status" in form.changed_data:
            # Record the decision and tell the owners.
            review_business(obj, request.user, obj.status, obj.status_reason)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        BusinessSettings.objects.get_or_create(business=form.instance)

    def has_delete_permission(self, request, obj=None):
        # Suspend instead, so history stays complete.
        return False


@admin.register(Membership)
class MembershipAdmin(ModelAdmin):
    list_display = ["user", "business", "role", "is_active"]
    list_filter = ["role", "is_active"]
    search_fields = ["user__email", "user__full_name", "business__name"]
    autocomplete_fields = ["user", "business"]
    list_select_related = ["user", "business"]
