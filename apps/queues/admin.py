from django.contrib import admin

from apps.common.admin import ReadOnlyAdmin

from .models import QueueDay


@admin.register(QueueDay)
class QueueDayAdmin(ReadOnlyAdmin):
    list_display = ["business", "date", "state", "delay_minutes", "opened_at", "closed_at"]
    list_filter = ["state"]
    search_fields = ["business__name"]
    date_hierarchy = "date"
    list_select_related = ["business"]
