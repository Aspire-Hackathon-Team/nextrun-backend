from django.contrib import admin

from apps.common.admin import ReadOnlyAdmin

from .models import ActivityLog


@admin.register(ActivityLog)
class ActivityLogAdmin(ReadOnlyAdmin):
    list_display = ["created_at", "business", "actor_name", "action", "message", "reason"]
    list_filter = ["action"]
    search_fields = ["message", "actor_name", "business__name"]
    date_hierarchy = "created_at"
    list_select_related = ["business"]
