from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.utils import timezone
from unfold.admin import ModelAdmin, TabularInline
from unfold.decorators import action, display
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from apps.businesses.models import Membership

from .models import User
from .services import revoke_all_sessions


class UserForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User
        fields = "__all__"


class NewUserForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("email", "full_name")
        field_classes = {"email": forms.EmailField}


class MembershipInline(TabularInline):
    model = Membership
    extra = 0
    tab = True
    autocomplete_fields = ["business"]
    fields = ["business", "role", "is_active"]


@admin.register(User)
class UserAdmin(DjangoUserAdmin, ModelAdmin):
    form = UserForm
    add_form = NewUserForm
    change_password_form = AdminPasswordChangeForm
    inlines = [MembershipInline]
    list_display = ["email", "full_name", "verified", "is_active", "is_staff", "created_at"]
    list_filter = ["is_active", "is_staff", ("email_verified_at", admin.EmptyFieldListFilter)]
    search_fields = ["email", "full_name", "phone"]
    ordering = ["-created_at"]
    readonly_fields = ["last_login", "created_at", "email_verified_at"]
    filter_horizontal = []
    actions = ["mark_verified", "deactivate"]
    fieldsets = [
        (None, {"fields": ["email", "password", "full_name", "phone"]}),
        ("Access", {"fields": ["is_active", "is_staff", "is_superuser"]}),
        ("Alerts", {"fields": ["notify_email", "notify_sms", "notify_whatsapp"]}),
        ("History", {"fields": ["email_verified_at", "last_login", "created_at"]}),
    ]
    add_fieldsets = [(None, {"fields": ["email", "full_name", "password1", "password2"]})]

    @display(description="Email confirmed", boolean=True)
    def verified(self, user):
        return user.email_verified_at is not None

    @action(description="Mark email as confirmed")
    def mark_verified(self, request, queryset):
        count = queryset.filter(email_verified_at__isnull=True).update(
            email_verified_at=timezone.now()
        )
        self.message_user(request, f"{count} account(s) marked as confirmed.")

    @action(description="Deactivate and sign out")
    def deactivate(self, request, queryset):
        # Never lock yourself out of the panel.
        users = list(queryset.exclude(pk=request.user.pk))
        for user in users:
            user.is_active = False
            user.save(update_fields=["is_active", "updated_at"])
            revoke_all_sessions(user)
        self.message_user(request, f"{len(users)} account(s) deactivated.")
