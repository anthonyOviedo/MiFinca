from decimal import Decimal, ROUND_HALF_UP

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class Role(models.TextChoices):
    SUPER_ADMIN = "super-admin", "Super Admin"
    ADMIN = "admin", "Admin"
    PEON_ADMIN = "peon-admin", "Peon Admin"
    COSECHADOR = "cosechador", "Cosechador"
    PEON = "peon", "Peon"


class Organization(models.Model):
    name = models.CharField(max_length=120, unique=True)
    created_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="organizations"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.PEON)
    organizations = models.ManyToManyField(Organization, blank=True, related_name="members")
    whatsapp = models.CharField(max_length=30, blank=True)
    avatar = models.ImageField(upload_to="profiles/", null=True, blank=True)

    def __str__(self) -> str:
        return f"{self.user.username} ({self.role})"


class Farm(models.Model):
    name = models.CharField(max_length=120)
    location = models.CharField(max_length=200)
    organization = models.ForeignKey(
        Organization,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="farms",
    )
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    size = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    elevation = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    plant_count = models.PositiveIntegerField(default=0)
    description = models.TextField(blank=True)
    pending_tasks = models.PositiveIntegerField(default=0)
    climate_temp_c = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    climate_humidity = models.PositiveSmallIntegerField(null=True, blank=True)
    climate_precip_mm = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    climate_wind_kph = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    climate_updated_at = models.DateTimeField(null=True, blank=True)
    area_polygon = models.JSONField(null=True, blank=True)

    def __str__(self) -> str:
        return self.name

    def climate_summary(self) -> str:
        parts = []
        if self.climate_temp_c is not None:
            parts.append(f"{self.climate_temp_c}C")
        if self.climate_humidity is not None:
            parts.append(f"Hum {self.climate_humidity}%")
        if self.climate_precip_mm is not None:
            parts.append(f"Lluvia {self.climate_precip_mm}mm")
        if self.climate_wind_kph is not None:
            parts.append(f"Viento {self.climate_wind_kph}kmh")
        return " / ".join(parts)

    def size_display_m2(self) -> str:
        if self.size is None:
            return "-"
        value = self.size.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        formatted = f"{value:,.0f}".replace(",", ".")
        return f"{formatted} m2"


class FarmTag(models.Model):
    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name="tag_pairs")
    key = models.CharField(max_length=40)
    value = models.CharField(max_length=120, blank=True)

    class Meta:
        unique_together = ("farm", "key")
        ordering = ["key"]

    def __str__(self) -> str:
        if self.value:
            return f"{self.key}={self.value}"
        return self.key


class CropRecord(models.Model):
    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name="crop_records")
    planting_date = models.DateField()
    size = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    quantity = models.PositiveIntegerField(default=0)
    location_detail = models.CharField(max_length=200)
    created_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="crop_records",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-planting_date", "-created_at"]

    def __str__(self) -> str:
        return f"{self.farm} {self.planting_date}"

    def size_display_m2(self) -> str:
        if self.size is None:
            return "-"
        value = self.size.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        formatted = f"{value:,.0f}".replace(",", ".")
        return f"{formatted} m2"


class CropImage(models.Model):
    record = models.ForeignKey(
        CropRecord, on_delete=models.CASCADE, related_name="images"
    )
    image = models.ImageField(upload_to="crop_records/")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["uploaded_at", "id"]

    def __str__(self) -> str:
        return f"Imagen {self.record_id}"


class TaskStatus(models.Model):
    name = models.CharField(max_length=60, unique=True)
    order = models.PositiveIntegerField(default=0)
    color = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self) -> str:
        return self.name


class Task(models.Model):
    title = models.CharField(max_length=140)
    description = models.TextField(blank=True)
    status = models.ForeignKey(
        TaskStatus, null=True, blank=True, on_delete=models.SET_NULL, related_name="tasks"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    due_date = models.DateField(null=True, blank=True)
    scheduled_date = models.DateField(null=True, blank=True)
    assigned_to = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_tasks"
    )
    farm = models.ForeignKey(Farm, null=True, blank=True, on_delete=models.SET_NULL, related_name="tasks")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs) -> None:
        if self.status is None:
            self.status = TaskStatus.objects.order_by("order", "id").first()
        super().save(*args, **kwargs)


class TaskComment(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="task_comments",
    )
    body = models.TextField()
    attachment = models.FileField(upload_to="task_comments/", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self) -> str:
        return f"{self.task} ({self.author})"


class HarvestReport(models.Model):
    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name="harvest_reports")
    report_date = models.DateField(default=timezone.localdate)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    unit = models.CharField(max_length=20, default="cajuelas")
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="harvest_reports",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-report_date", "-created_at"]

    def __str__(self) -> str:
        return f"{self.farm} ({self.report_date})"


class HarvestAllocation(models.Model):
    report = models.ForeignKey(
        HarvestReport, on_delete=models.CASCADE, related_name="allocations"
    )
    harvester = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="harvest_allocations",
    )
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self) -> str:
        return f"{self.harvester} {self.quantity}"
