from django.contrib import admin

from .models import (
    AgronomyDocument,
    AgronomyRecommendation,
    CareEvent,
    CropImage,
    CropRecord,
    Farm,
    FarmClimateMonthly,
    FarmScan3D,
    FarmWeatherForecast,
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

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("organizations")

    def organizations_list(self, obj):
        return ", ".join(org.name for org in obj.organizations.all())

    organizations_list.short_description = "Organizaciones"


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "created_by", "created_at")
    search_fields = ("name",)


@admin.register(HarvestReport)
class HarvestReportAdmin(admin.ModelAdmin):
    list_display = (
        "report_date",
        "farm",
        "quantity",
        "unit",
        "price_per_cajuela",
        "created_by",
    )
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
    list_display = (
        "farm",
        "crop_name",
        "species_name",
        "variety_name",
        "planting_date",
        "quantity",
        "location_detail",
        "health_status",
        "created_by",
    )
    list_filter = ("planting_date", "farm", "crop_name", "health_status")
    search_fields = ("farm__name", "crop_name", "species_name", "variety_name", "location_detail")
    inlines = [CropImageInline]


@admin.register(FarmWeatherForecast)
class FarmWeatherForecastAdmin(admin.ModelAdmin):
    list_display = ("farm", "forecast_date", "temp_min_c", "temp_max_c", "precipitation_mm", "wind_kph")
    list_filter = ("forecast_date", "farm")
    search_fields = ("farm__name",)


@admin.register(AgronomyDocument)
class AgronomyDocumentAdmin(admin.ModelAdmin):
    list_display = ("title", "library_name", "crop", "topic", "source_name", "uploaded_by", "country", "last_synced_at")
    list_filter = ("library_name", "crop", "topic", "source_name", "country")
    search_fields = ("title", "summary", "source_url", "library_name")


@admin.register(AgronomyRecommendation)
class AgronomyRecommendationAdmin(admin.ModelAdmin):
    list_display = ("farm", "created_by", "status", "created_at", "applied_at")
    list_filter = ("status", "farm")
    search_fields = ("farm__name", "prompt", "answer_text")


@admin.register(FarmClimateMonthly)
class FarmClimateMonthlyAdmin(admin.ModelAdmin):
    list_display = ("farm", "year", "month", "precip_mm_sum", "temp_max_avg_c", "temp_min_avg_c", "wind_max_avg_kph", "sunshine_hours_sum", "last_synced_at")
    list_filter = ("farm", "year")
    search_fields = ("farm__name",)
    ordering = ("farm", "-year", "-month")


@admin.register(FarmScan3D)
class FarmScan3DAdmin(admin.ModelAdmin):
    list_display = ("farm", "name", "latitude", "longitude", "file_size_bytes", "created_by", "created_at")
    list_filter = ("farm",)
    search_fields = ("farm__name", "name", "description")
    readonly_fields = ("file_size_bytes", "created_at")


@admin.register(CareEvent)
class CareEventAdmin(admin.ModelAdmin):
    list_display = ("crop_record", "event_type", "event_date", "created_by", "created_at")
    list_filter = ("event_type", "event_date")
    search_fields = ("crop_record__crop_name", "crop_record__species_name", "note")
    autocomplete_fields = ()
