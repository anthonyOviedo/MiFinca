import math
import uuid
from decimal import Decimal, ROUND_HALF_UP

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone

_M2_PER_MANZANA = Decimal("6987")
_M2_PER_HA = Decimal("10000")


def _fmt(value: Decimal, decimals: int) -> str:
    quantizer = Decimal("1") if decimals == 0 else Decimal(f"0.{'0' * decimals}")
    return f"{value.quantize(quantizer, rounding=ROUND_HALF_UP):,}".replace(",", ".")


def _format_area(size) -> str:
    if size is None:
        return "-"
    sqm = Decimal(str(size))
    sqm_str = f"{_fmt(sqm, 0)} m²"
    if sqm >= _M2_PER_HA:
        ha = sqm / _M2_PER_HA
        mz = sqm / _M2_PER_MANZANA
        return f"{sqm_str} · {_fmt(ha, 2)} ha · {_fmt(mz, 2)} mz"
    if sqm >= _M2_PER_MANZANA:
        mz = sqm / _M2_PER_MANZANA
        return f"{sqm_str} · {_fmt(mz, 2)} mz"
    return sqm_str


class Role(models.TextChoices):
    SUPER_ADMIN = "super-admin", "Super Admin"
    ADMIN = "admin", "Admin"
    PEON_ADMIN = "peon-admin", "Peon Admin"
    COSECHADOR = "cosechador", "Cosechador"
    PEON = "peon", "Peon"


DEFAULT_AGRONOMY_LIBRARY_NAME = "Biblioteca de cafe"
DEFAULT_AGRONOMY_LIBRARY_PRESETS = (
    {
        "name": DEFAULT_AGRONOMY_LIBRARY_NAME,
        "description": "Fuentes tecnicas para cafe y manejo agronomico.",
        "crop": "cafe",
    },
    {
        "name": "Botanica general de la region",
        "description": "Material general sobre botanica util para la region.",
        "crop": "botanica",
    },
    {
        "name": "Arboles de la region America Central",
        "description": "Guias y referencias de arboles de America Central.",
        "crop": "arboles",
    },
)


def unique_global_name(model, name, exclude_pk=None):
    """Devuelve un nombre único global para `model`. Si `name` ya existe,
    le agrega un sufijo numérico al final (CASA -> CASA 2 -> CASA 3 ...)."""
    base = (name or "").strip()
    if not base:
        return base
    qs = model.objects.all()
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    if not qs.filter(name=base).exists():
        return base
    n = 2
    while qs.filter(name=f"{base} {n}").exists():
        n += 1
    return f"{base} {n}"


class Organization(models.Model):
    name = models.CharField(max_length=120, unique=True)
    created_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="organizations"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        if update_fields is None or "name" in update_fields:
            self.name = unique_global_name(Organization, self.name, exclude_pk=self.pk)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.PEON)
    organizations = models.ManyToManyField(Organization, blank=True, related_name="members")
    whatsapp = models.CharField(max_length=30, blank=True)
    avatar = models.ImageField(upload_to="profiles/", null=True, blank=True)
    oidc_sub = models.CharField(max_length=255, blank=True, db_index=True)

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
    climate_temp_c = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    climate_humidity = models.PositiveSmallIntegerField(null=True, blank=True)
    climate_precip_mm = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    climate_wind_kph = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    climate_updated_at = models.DateTimeField(null=True, blank=True)
    area_polygon = models.JSONField(null=True, blank=True)
    harvesters = models.ManyToManyField(
        User,
        blank=True,
        related_name="farms_as_harvester",
    )

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        if update_fields is None or "name" in update_fields:
            self.name = unique_global_name(Farm, self.name, exclude_pk=self.pk)
        super().save(*args, **kwargs)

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
        return _format_area(self.size)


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
    class PlantCategory(models.TextChoices):
        CULTIVO = "cultivo", "Cultivo"
        ARBOL = "arbol", "Arbol"
        PLANTA = "planta", "Planta"

    class PhenologicalStage(models.TextChoices):
        GERMINACION = "germinacion", "Germinacion"
        CRECIMIENTO = "crecimiento", "Crecimiento"
        FLORACION = "floracion", "Floracion"
        FRUCTIFICACION = "fructificacion", "Fructificacion"
        COSECHA = "cosecha", "Cosecha"
        RENOVACION = "renovacion", "Renovacion"

    class ShadeLevel(models.TextChoices):
        BAJA = "baja", "Baja"
        MEDIA = "media", "Media"
        ALTA = "alta", "Alta"

    class HealthStatus(models.TextChoices):
        SIN_REGISTRO = "sin_registro", "Sin registro"
        ESTABLE = "estable", "Estable"
        OBSERVACION = "observacion", "En observacion"
        ALERTA_BROCA = "alerta_broca", "Alerta broca"
        ALERTA_ROYA = "alerta_roya", "Alerta roya"
        ESTRES_HIDRICO = "estres_hidrico", "Estres hidrico"

    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name="crop_records")
    crop_name = models.CharField(max_length=80, default="Cafe")
    species_name = models.CharField(max_length=120, blank=True)
    variety_name = models.CharField(max_length=120, blank=True)
    category = models.CharField(
        max_length=20,
        choices=PlantCategory.choices,
        default=PlantCategory.PLANTA,
    )
    phenological_stage = models.CharField(
        max_length=30,
        choices=PhenologicalStage.choices,
        blank=True,
    )
    shade_level = models.CharField(max_length=20, choices=ShadeLevel.choices, blank=True)
    health_status = models.CharField(
        max_length=30,
        choices=HealthStatus.choices,
        default=HealthStatus.SIN_REGISTRO,
        blank=True,
    )
    planting_date = models.DateField()
    size = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    quantity = models.PositiveIntegerField(default=0)
    location_detail = models.CharField(max_length=200)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    soil_notes = models.TextField(blank=True)
    last_pruning_date = models.DateField(null=True, blank=True)
    last_fertilization_date = models.DateField(null=True, blank=True)
    watering_frequency_days = models.PositiveSmallIntegerField(default=3)
    fertilization_frequency_days = models.PositiveSmallIntegerField(default=60)
    pruning_frequency_days = models.PositiveSmallIntegerField(default=180)
    water_visible = models.BooleanField(default=True)
    fertilizer_visible = models.BooleanField(default=True)
    pruning_visible = models.BooleanField(default=True)
    ai_fertilization_recommendation = models.TextField(blank=True)
    ai_fertilization_recommended_days = models.PositiveSmallIntegerField(null=True, blank=True)
    ai_fertilization_generated_at = models.DateTimeField(null=True, blank=True)
    marker_icon = models.CharField(max_length=40, blank=True)
    area_color = models.CharField(max_length=9, blank=True)
    area_geojson = models.JSONField(null=True, blank=True)
    detection_source = models.CharField(max_length=20, blank=True)
    detection_meta = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="crop_records",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    DEFAULT_AREA_COLOR = "#4caf50"
    AREA_PAD_DEG = 0.000009  # ~1 m de holgura: los puntos como límite + 1 metro

    class Meta:
        ordering = ["-planting_date", "-created_at"]

    def __str__(self) -> str:
        return f"{self.farm} {self.planting_date}"

    def color_or_default(self) -> str:
        return self.area_color or self.DEFAULT_AREA_COLOR

    def recompute_area(self, save: bool = True) -> None:
        """Recalcula el bounding box (rectángulo recto) y el centroide a partir
        de los puntos (matas). El área (subcuadro) SOLO existe para cultivos;
        árboles y plantas únicas son un punto sin área."""
        pts = [
            (float(p.latitude), float(p.longitude))
            for p in self.points.all()
            if p.latitude is not None and p.longitude is not None
        ]
        update_fields = ["area_geojson"]
        if not pts:
            self.area_geojson = None
            if save:
                self.save(update_fields=update_fields)
            return
        lats = [p[0] for p in pts]
        lons = [p[1] for p in pts]
        if self.category == self.PlantCategory.CULTIVO:
            self.area_geojson = self._oriented_area_polygon(pts)
        else:
            self.area_geojson = None
        self.latitude = sum(lats) / len(lats)
        self.longitude = sum(lons) / len(lons)
        update_fields += ["latitude", "longitude"]
        if save:
            self.save(update_fields=update_fields)

    def _oriented_area_polygon(self, pts) -> dict:
        """Rectángulo de área mínima ORIENTADO según el eje principal de las
        matas (PCA 2D). Sigue la dirección de la siembra para que el subcuadro
        coincida con los puntos aunque estén en diagonal."""
        pad = self.AREA_PAD_DEG
        n = len(pts)
        lat0 = sum(p[0] for p in pts) / n
        lon0 = sum(p[1] for p in pts) / n
        k = math.cos(math.radians(lat0)) or 1e-9
        # Coordenadas locales planas (corrige la compresión de longitud).
        xs = [(p[1] - lon0) * k for p in pts]
        ys = [(p[0] - lat0) for p in pts]
        cxx = sum(x * x for x in xs) / n
        cyy = sum(y * y for y in ys) / n
        cxy = sum(xs[i] * ys[i] for i in range(n)) / n
        theta = 0.5 * math.atan2(2 * cxy, cxx - cyy)
        ux, uy = math.cos(theta), math.sin(theta)
        vx, vy = -math.sin(theta), math.cos(theta)
        a = [xs[i] * ux + ys[i] * uy for i in range(n)]
        b = [xs[i] * vx + ys[i] * vy for i in range(n)]
        amin, amax = min(a) - pad, max(a) + pad
        bmin, bmax = min(b) - pad, max(b) + pad
        ring = []
        for a_, b_ in [(amin, bmin), (amax, bmin), (amax, bmax), (amin, bmax)]:
            x = a_ * ux + b_ * vx
            y = a_ * uy + b_ * vy
            ring.append([lon0 + x / k, lat0 + y])
        ring.append(ring[0])
        return {"type": "Polygon", "coordinates": [ring]}

    def _last_event_date(self, event_type: str):
        evt = self.care_events.filter(event_type=event_type).order_by("-event_date").first()
        return evt.event_date if evt else None

    def _last_rain_reset_date(self):
        from .care import RAIN_RESET_MM_THRESHOLD

        baseline = self._last_event_date(CareEvent.EventType.RIEGA)
        forecasts = self.farm.weather_forecasts.all()
        if baseline is not None:
            forecasts = forecasts.filter(forecast_date__gt=baseline)
        rain = (
            forecasts.filter(precipitation_mm__gte=RAIN_RESET_MM_THRESHOLD)
            .order_by("-forecast_date")
            .first()
        )
        return rain.forecast_date if rain else None

    def last_watering_effective_date(self):
        manual = self._last_event_date(CareEvent.EventType.RIEGA)
        rain = self._last_rain_reset_date()
        candidates = [d for d in (manual, rain) if d is not None]
        return max(candidates) if candidates else None

    def last_fertilization_effective_date(self):
        from datetime import date as _date

        manual = self._last_event_date(CareEvent.EventType.ABONO)
        if manual:
            return manual
        if self.last_fertilization_date:
            return self.last_fertilization_date
        return None

    def last_pruning_effective_date(self):
        manual = self._last_event_date(CareEvent.EventType.PODA)
        if manual:
            return manual
        if self.last_pruning_date:
            return self.last_pruning_date
        return None

    @staticmethod
    def _health_from_age(days_since: int | None, frequency_days: int) -> int:
        if frequency_days <= 0:
            return 100
        if days_since is None:
            return 0
        ratio = days_since / float(frequency_days)
        health = int(round((1.0 - ratio) * 100))
        return max(0, min(100, health))

    @property
    def water_health(self) -> int:
        from datetime import date as _date

        last = self.last_watering_effective_date()
        if last is None:
            return 0
        days = (_date.today() - last).days
        return self._health_from_age(days, self.watering_frequency_days)

    @property
    def fertilizer_health(self) -> int:
        from datetime import date as _date

        last = self.last_fertilization_effective_date()
        if last is None:
            return 0
        days = (_date.today() - last).days
        freq = self.ai_fertilization_recommended_days or self.fertilization_frequency_days
        return self._health_from_age(days, freq)

    @property
    def pruning_age_pct(self) -> int:
        """0% = recién podada, 100% = alcanzó frecuencia (toca podar)."""
        from datetime import date as _date

        last = self.last_pruning_effective_date()
        if last is None or self.pruning_frequency_days <= 0:
            return 0
        days = (_date.today() - last).days
        ratio = days / float(self.pruning_frequency_days)
        return max(0, min(100, int(round(ratio * 100))))

    @property
    def pruning_moon_quality_pct(self) -> int:
        from .care import moon_pruning_quality_pct
        return moon_pruning_quality_pct()

    @property
    def pruning_health(self) -> int:
        """Compat: 100 - age_pct (cuanto queda hasta tocar podar)."""
        return max(0, 100 - self.pruning_age_pct)

    def care_summary(self) -> dict:
        from datetime import date as _date
        from .care import current_moon_phase, days_until_next_waning

        today = _date.today()
        last_water = self.last_watering_effective_date()
        rain_reset = self._last_rain_reset_date()
        last_fert = self.last_fertilization_effective_date()
        last_prune = self.last_pruning_effective_date()
        phase, _phase_age = current_moon_phase()

        def _days(d):
            return (today - d).days if d else None

        return {
            "water": {
                "health": self.water_health,
                "last_date": last_water.isoformat() if last_water else None,
                "days_since": _days(last_water),
                "frequency_days": self.watering_frequency_days,
                "rain_reset_date": rain_reset.isoformat() if rain_reset else None,
            },
            "fertilizer": {
                "health": self.fertilizer_health,
                "last_date": last_fert.isoformat() if last_fert else None,
                "days_since": _days(last_fert),
                "frequency_days": self.ai_fertilization_recommended_days or self.fertilization_frequency_days,
                "user_frequency_days": self.fertilization_frequency_days,
                "ai_recommended_days": self.ai_fertilization_recommended_days,
                "ai_recommendation": self.ai_fertilization_recommendation,
            },
            "pruning": {
                "health": self.pruning_health,
                "age_pct": self.pruning_age_pct,
                "moon_quality_pct": self.pruning_moon_quality_pct,
                "last_date": last_prune.isoformat() if last_prune else None,
                "days_since": _days(last_prune),
                "frequency_days": self.pruning_frequency_days,
                "moon_phase": phase,
                "days_to_waning": days_until_next_waning(),
                "ready_for_pruning": phase == "menguante",
            },
        }

    def height_display(self) -> str:
        if self.size is None:
            return "-"
        value = Decimal(str(self.size))
        return f"{_fmt(value, 2)} m"

    @property
    def display_name(self) -> str:
        parts = []
        seen = set()
        for candidate in (self.crop_name, self.species_name, self.variety_name):
            cleaned = (candidate or "").strip()
            if not cleaned:
                continue
            key = cleaned.casefold()
            if key in seen:
                continue
            seen.add(key)
            parts.append(cleaned)
        if parts:
            return " ".join(parts)
        return self.get_category_display()


class FarmWeatherForecast(models.Model):
    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name="weather_forecasts")
    forecast_date = models.DateField()
    temp_min_c = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    temp_max_c = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    precipitation_mm = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    wind_kph = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    weather_code = models.IntegerField(null=True, blank=True)
    sunshine_hours = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    fetched_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["forecast_date", "id"]
        unique_together = ("farm", "forecast_date")

    def __str__(self) -> str:
        return f"{self.farm} {self.forecast_date}"


class AgronomyDocument(models.Model):
    library_name = models.CharField(max_length=120, default=DEFAULT_AGRONOMY_LIBRARY_NAME)
    crop = models.CharField(max_length=60, default="cafe")
    title = models.CharField(max_length=220)
    topic = models.CharField(max_length=80, blank=True)
    source_name = models.CharField(max_length=120)
    source_url = models.URLField(blank=True)
    country = models.CharField(max_length=80, blank=True)
    content_type = models.CharField(max_length=80, blank=True)
    file = models.FileField(upload_to="agronomy_docs/", blank=True)
    uploaded_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="uploaded_agronomy_documents",
    )
    summary = models.TextField(blank=True)
    extracted_text = models.TextField(blank=True)
    last_synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["library_name", "crop", "source_name", "title"]

    def __str__(self) -> str:
        return f"{self.library_name} · {self.source_name}: {self.title}"


class AgronomyRecommendation(models.Model):
    class RecommendationStatus(models.TextChoices):
        DRAFT = "draft", "Draft"
        APPLIED = "applied", "Applied"
        PARTIAL = "partial", "Partial"
        DISMISSED = "dismissed", "Dismissed"

    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name="agronomy_recommendations")
    crop_record = models.ForeignKey(
        CropRecord,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="agronomy_recommendations",
    )
    created_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="agronomy_recommendations",
    )
    prompt = models.TextField(blank=True)
    answer_text = models.TextField(blank=True)
    recommendation_data = models.JSONField(default=list, blank=True)
    supporting_context = models.JSONField(default=dict, blank=True)
    applied_task_ids = models.JSONField(default=list, blank=True)
    status = models.CharField(
        max_length=20,
        choices=RecommendationStatus.choices,
        default=RecommendationStatus.DRAFT,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    applied_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"Recomendacion {self.farm_id} {self.created_at:%Y-%m-%d}"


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


class CropPoint(models.Model):
    """Una mata (punto) de un cultivo. El área del cultivo es el bounding box
    de todos sus puntos. Los puntos pueden ser manuales, detectados desde el
    ortomosaico (CV/IA) o estimados bajo la copa de un árbol."""

    class Source(models.TextChoices):
        MANUAL = "manual", "Manual"
        AERIAL_CV = "aerial_cv", "Detección CV"
        AERIAL_AI = "aerial_ai", "Detección IA"
        PREDICTED = "predicted", "Estimado bajo copa"

    record = models.ForeignKey(
        CropRecord, on_delete=models.CASCADE, related_name="points"
    )
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    is_estimated = models.BooleanField(default=False)
    source = models.CharField(
        max_length=20, choices=Source.choices, default=Source.MANUAL
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"Mata {self.record_id} ({self.latitude}, {self.longitude})"


class CropDetectionRun(models.Model):
    """Auditoría de una corrida de detección de cultivos sobre un ortomosaico.
    Guarda el resultado (puntos propuestos + métricas) para revisión antes de
    materializar los CropRecord/CropPoint."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pendiente"
        PROCESSING = "processing", "Procesando"
        READY = "ready", "Listo"
        FAILED = "failed", "Fallido"

    farm = models.ForeignKey(
        Farm, on_delete=models.CASCADE, related_name="detection_runs"
    )
    aerial_map = models.ForeignKey(
        "FarmAerialMap", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="detection_runs",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    result_json = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)
    created_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="detection_runs",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"DetectionRun finca={self.farm_id} status={self.status}"


class CareEvent(models.Model):
    """Registro de un cuidado aplicado a una planta: riega, abono o poda."""

    class EventType(models.TextChoices):
        RIEGA = "riega", "Riega"
        ABONO = "abono", "Abono"
        PODA = "poda", "Poda"

    class FertilizerType(models.TextChoices):
        NPK = "npk", "NPK"
        ORGANICO = "organico", "Orgánico"
        GENERAL = "general", "General"

    crop_record = models.ForeignKey(
        CropRecord, on_delete=models.CASCADE, related_name="care_events"
    )
    event_type = models.CharField(max_length=20, choices=EventType.choices)
    event_date = models.DateField()
    note = models.TextField(blank=True)
    # Detalle de abono (control químico). Solo aplica a event_type=abono.
    fertilizer_type = models.CharField(
        max_length=20, choices=FertilizerType.choices, blank=True
    )
    npk_n = models.PositiveSmallIntegerField(null=True, blank=True)
    npk_p = models.PositiveSmallIntegerField(null=True, blank=True)
    npk_k = models.PositiveSmallIntegerField(null=True, blank=True)
    objective = models.CharField(max_length=40, blank=True)
    created_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="care_events"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-event_date", "-id"]
        indexes = [models.Index(fields=["crop_record", "event_type", "-event_date"])]

    def __str__(self) -> str:
        return f"{self.get_event_type_display()} {self.crop_record_id} {self.event_date}"

    def npk_display(self) -> str:
        if self.fertilizer_type != self.FertilizerType.NPK:
            return ""
        parts = [self.npk_n, self.npk_p, self.npk_k]
        if all(p is not None for p in parts):
            return "-".join(str(p) for p in parts)
        return ""

    def abono_label(self) -> str:
        """Resumen legible del abono: 'NPK 15-15-15 · enraizamiento'."""
        if self.event_type != self.EventType.ABONO:
            return ""
        bits = []
        if self.fertilizer_type:
            label = self.get_fertilizer_type_display()
            npk = self.npk_display()
            bits.append(f"{label} {npk}".strip())
        if self.objective:
            bits.append(self.objective)
        return " · ".join(bits)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        cr = self.crop_record
        fields = []
        if self.event_type == self.EventType.PODA:
            if cr.last_pruning_date is None or self.event_date > cr.last_pruning_date:
                cr.last_pruning_date = self.event_date
                fields.append("last_pruning_date")
        elif self.event_type == self.EventType.ABONO:
            if cr.last_fertilization_date is None or self.event_date > cr.last_fertilization_date:
                cr.last_fertilization_date = self.event_date
                fields.append("last_fertilization_date")
        if fields:
            cr.save(update_fields=fields)


class PlantCareMetric(models.Model):
    """Métrica de cuidado personalizada por planta (más allá de agua/abono/poda).

    El usuario elige un ícono del catálogo y una frecuencia. Cada métrica tiene
    su propio `last_event_date` para calcular el % de avance.
    """

    record = models.ForeignKey(
        CropRecord, on_delete=models.CASCADE, related_name="care_metrics"
    )
    slug = models.CharField(max_length=60)
    name = models.CharField(max_length=80)
    icon_path = models.CharField(max_length=200)
    frequency_days = models.PositiveSmallIntegerField(default=30)
    last_event_date = models.DateField(null=True, blank=True)
    is_visible = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self) -> str:
        return f"{self.name} · {self.record_id}"

    def age_pct(self) -> int:
        from datetime import date as _date

        if self.last_event_date is None or self.frequency_days <= 0:
            return 0
        days = (_date.today() - self.last_event_date).days
        ratio = days / float(self.frequency_days)
        return max(0, min(100, int(round(ratio * 100))))

    def days_remaining(self) -> int | None:
        from datetime import date as _date

        # Sin eventos aún: queda el periodo completo (muestra la frecuencia
        # configurada, p. ej. "90 días", en vez de "—").
        if self.last_event_date is None:
            return self.frequency_days
        return self.frequency_days - (_date.today() - self.last_event_date).days


class PlantScan(models.Model):
    """A BotScora snapshot: a photo of a plant taken on a given day plus
    the AI recommendation generated from the plant context at that moment."""

    record = models.ForeignKey(
        CropRecord, on_delete=models.CASCADE, related_name="scans"
    )
    image = models.ImageField(upload_to="plant_scans/")
    ai_text = models.TextField(blank=True)
    ai_model = models.CharField(max_length=80, blank=True)
    ai_tasks = models.JSONField(default=list, blank=True)
    context_snapshot = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="plant_scans",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"Scan planta {self.record_id} {self.created_at:%Y-%m-%d}"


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
    price_per_cajuela = models.DecimalField(max_digits=10, decimal_places=2, default=0)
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

    @property
    def total_pay(self) -> Decimal:
        return (self.quantity or Decimal("0")) * (self.price_per_cajuela or Decimal("0"))


class HarvestReceiverInvoice(models.Model):
    farm = models.ForeignKey(
        Farm, on_delete=models.CASCADE, related_name="receiver_invoices"
    )
    report_date = models.DateField(default=timezone.localdate)
    receiver_name = models.CharField(max_length=120, blank=True)
    quantity_received = models.DecimalField(max_digits=10, decimal_places=2)
    unit = models.CharField(max_length=20, default="cajuelas")
    invoice_file = models.FileField(upload_to="receiver_invoices/")
    notes = models.TextField(blank=True)
    uploaded_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="uploaded_receiver_invoices",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-report_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["farm", "report_date"],
                name="unique_receiver_invoice_per_farm_day",
            )
        ]

    def __str__(self) -> str:
        return f"Factura {self.farm} ({self.report_date})"


class FarmAerialMap(models.Model):
    """Aerial map generated from a drone video for a farm.

    The pipeline extracts keyframes from the video, stitches them with OpenCV
    and stores the resulting mosaic image. The user can then position the
    overlay on top of the farm's Leaflet map and persist the corner bounds.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pendiente"
        PROCESSING = "processing", "Procesando"
        READY = "ready", "Listo"
        FAILED = "failed", "Fallido"

    farm = models.ForeignKey(
        Farm, on_delete=models.CASCADE, related_name="aerial_maps"
    )
    video = models.FileField(upload_to="aerial_videos/")
    image = models.ImageField(upload_to="aerial_maps/", blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    error = models.TextField(blank=True)
    bounds_json = models.JSONField(null=True, blank=True)
    frame_count = models.PositiveSmallIntegerField(default=0)
    processing_progress = models.PositiveSmallIntegerField(default=0)
    processing_stage = models.CharField(max_length=120, blank=True)
    processing_log = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="aerial_maps",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def append_processing_log(self, message: str) -> bool:
        cleaned = (message or "").strip()
        if not cleaned:
            return False
        entries = list(self.processing_log or [])
        entries.append(
            {
                "at": timezone.now().isoformat(),
                "message": cleaned,
            }
        )
        self.processing_log = entries[-10:]
        return True

    def set_processing_state(
        self,
        *,
        progress: int | None = None,
        stage: str | None = None,
        message: str | None = None,
        status: str | None = None,
        error: str | None = None,
        clear_error: bool = False,
        reset_log: bool = False,
    ) -> None:
        update_fields: list[str] = []
        if reset_log:
            self.processing_log = []
            update_fields.append("processing_log")
        if progress is not None:
            self.processing_progress = max(0, min(100, int(progress)))
            update_fields.append("processing_progress")
        if stage is not None:
            self.processing_stage = (stage or "").strip()
            update_fields.append("processing_stage")
        if status is not None:
            self.status = status
            update_fields.append("status")
        if clear_error and self.error:
            self.error = ""
            update_fields.append("error")
        if error is not None:
            self.error = (error or "")[:1000]
            update_fields.append("error")
        if self.append_processing_log(message or ""):
            update_fields.append("processing_log")

        if update_fields:
            unique_fields = []
            for field in update_fields:
                if field not in unique_fields:
                    unique_fields.append(field)
            unique_fields.append("updated_at")
            self.save(update_fields=unique_fields)

    def __str__(self) -> str:
        return f"AerialMap finca={self.farm_id} status={self.status}"


class FarmClimateMonthly(models.Model):
    """Agregado mensual de clima histórico para una finca (Open-Meteo Archive).

    Una fila por (finca, año, mes). Refrescada bajo demanda desde el endpoint.
    """

    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name="climate_monthly")
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    precip_mm_sum = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    temp_max_avg_c = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    temp_min_avg_c = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    wind_max_avg_kph = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    sunshine_hours_sum = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    days_sampled = models.PositiveSmallIntegerField(default=0)
    last_synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["farm", "year", "month"]
        unique_together = ("farm", "year", "month")
        indexes = [models.Index(fields=["farm", "year", "month"])]

    def __str__(self) -> str:
        return f"{self.farm} {self.year}-{self.month:02d}"


class FarmScan3D(models.Model):
    """Escaneo 3D (GLB/USDZ) georreferenciado en una finca.

    El productor lo captura con iPhone (Scaniverse, Polycam, etc.), exporta
    GLB y lo sube. Se muestra como marcador en el mapa de la finca y se abre
    en model-viewer al hacer click.
    """

    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name="scans_3d")
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    model_file = models.FileField(upload_to="farm_scans_3d/")
    poster_image = models.ImageField(upload_to="farm_scans_3d/posters/", null=True, blank=True)
    file_size_bytes = models.PositiveBigIntegerField(default=0)
    created_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="farm_scans_3d"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"Scan3D {self.farm_id} {self.name}"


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


class FarmQuickRegisterToken(models.Model):
    farm = models.ForeignKey(
        Farm,
        on_delete=models.CASCADE,
        related_name="quick_register_tokens",
    )
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_quick_tokens",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"QR {self.farm} ({'activo' if self.is_active else 'inactivo'})"


class QuickRegistration(models.Model):
    token = models.ForeignKey(
        FarmQuickRegisterToken,
        on_delete=models.CASCADE,
        related_name="registrations",
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="quick_registrations",
    )
    registered_at = models.DateTimeField(auto_now_add=True)
    was_new_user = models.BooleanField(default=False)

    class Meta:
        ordering = ["-registered_at"]

    def __str__(self) -> str:
        return f"{self.user} via {self.token.farm}"
