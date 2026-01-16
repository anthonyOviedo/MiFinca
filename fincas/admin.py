from django.contrib import admin

from .models import (
    CropImage,
    CropRecord,
    Farm,
    HarvestAllocation,
    HarvestReport,
    Organization,
    Profile,
    Task,
    TaskComment,
    TaskStatus,
)


@admin.register(Farm)
class FarmAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "location",
        "organization",
        "latitude",
        "longitude",
        "elevation",
        "plant_count",
        "pending_tasks",
        "climate_updated_at",
    )
    search_fields = ("name", "location")


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("title", "status", "due_date", "scheduled_date", "assigned_to", "farm")
    list_filter = ("status", "farm")
    search_fields = ("title", "description")


@admin.register(TaskStatus)
class TaskStatusAdmin(admin.ModelAdmin):
    list_display = ("name", "order", "color")
    ordering = ("order", "id")


@admin.register(TaskComment)
class TaskCommentAdmin(admin.ModelAdmin):
    list_display = ("task", "author", "created_at", "attachment")
    search_fields = ("task__title", "author__username", "body")


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "whatsapp", "organizations_list")
    list_filter = ("role", "organizations")

    def organizations_list(self, obj):
        return ", ".join(org.name for org in obj.organizations.all())

    organizations_list.short_description = "Organizaciones"


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "created_by", "created_at")
    search_fields = ("name",)


@admin.register(HarvestReport)
class HarvestReportAdmin(admin.ModelAdmin):
    list_display = ("report_date", "farm", "quantity", "unit", "created_by")
    list_filter = ("report_date", "farm")
    search_fields = ("farm__name", "notes", "created_by__username")


@admin.register(HarvestAllocation)
class HarvestAllocationAdmin(admin.ModelAdmin):
    list_display = ("report", "harvester", "quantity", "created_at")
    list_filter = ("report__report_date", "harvester")


class CropImageInline(admin.TabularInline):
    model = CropImage
    extra = 0


@admin.register(CropRecord)
class CropRecordAdmin(admin.ModelAdmin):
    list_display = ("farm", "planting_date", "size", "quantity", "location_detail", "created_by")
    list_filter = ("planting_date", "farm")
    search_fields = ("farm__name", "location_detail")
    inlines = [CropImageInline]
