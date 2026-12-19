from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from .models import Professional, Service, ServiceType, Shift


@admin.register(ServiceType)
class ServiceTypeAdmin(ModelAdmin):
    list_display = ["name", "category", "is_active"]
    list_filter = ["category", "is_active"]
    search_fields = ["name"]
    list_select_related = ["category"]


@admin.register(Service)
class ServiceAdmin(ModelAdmin):
    list_display = ["name", "business", "service_type", "duration_minutes", "price", "is_active"]
    list_filter = ["is_active", "service_type__category"]
    search_fields = ["name", "business__name"]
    autocomplete_fields = ["business", "service_type"]
    list_select_related = ["business", "service_type"]


class ShiftInline(TabularInline):
    model = Shift
    extra = 0


@admin.register(Professional)
class ProfessionalAdmin(ModelAdmin):
    list_display = ["display_name", "title", "business", "user", "is_active"]
    list_filter = ["is_active"]
    search_fields = ["display_name", "business__name", "user__email"]
    autocomplete_fields = ["business", "user", "services"]
    list_select_related = ["business", "user"]
    inlines = [ShiftInline]
