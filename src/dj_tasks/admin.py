from django.contrib import admin

from .models import Area, Task


@admin.register(Area)
class AreaAdmin(admin.ModelAdmin):
    list_display = ["name", "user", "color", "sort_order", "is_archived"]
    list_filter = ["is_archived"]
    search_fields = ["name"]


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ["title", "user", "status", "area", "energy", "estimate_minutes", "planned_for", "is_frog", "parent"]
    list_filter = ["status", "energy", "is_frog", "area"]
    search_fields = ["title", "first_step", "notes"]
    raw_id_fields = ["parent"]
    date_hierarchy = "created_at"
    readonly_fields = ["created_at", "updated_at"]
