from django.contrib import admin

from .models import AIModel, Mission, SubTask


@admin.register(AIModel)
class AIModelAdmin(admin.ModelAdmin):
    list_display = ["name", "basket", "priority", "cost_in", "cost_out", "active"]
    list_filter = ["basket", "active"]
    list_editable = ["priority", "active"]


class SubTaskInline(admin.TabularInline):
    model = SubTask
    extra = 0
    fields = ["ref", "kind", "status", "model", "sensitive", "attempts", "cost_usd"]
    readonly_fields = fields


@admin.register(Mission)
class MissionAdmin(admin.ModelAdmin):
    list_display = ["id", "status", "budget_usd", "claude_cost", "created_at"]
    list_filter = ["status"]
    inlines = [SubTaskInline]


@admin.register(SubTask)
class SubTaskAdmin(admin.ModelAdmin):
    list_display = ["id", "mission", "ref", "kind", "status", "model", "sensitive", "attempts"]
    list_filter = ["status", "kind", "sensitive"]
