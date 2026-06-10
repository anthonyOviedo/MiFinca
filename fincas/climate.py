"""Histórico climático por finca: fetch + agregado mensual.

Open-Meteo Archive API (gratis, sin API key):
  https://archive-api.open-meteo.com/v1/archive

Trae datos diarios para N años atrás, agrega por mes y guarda en
FarmClimateMonthly. Usamos el endpoint /forecast para la cola
(próximos 7 días) que se grafica como extensión del año actual.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

import requests
from django.db.models import Max
from django.utils import timezone

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
DEFAULT_YEARS = 5
HTTP_TIMEOUT = 25.0

# Cache freshness windows
HISTORY_STALE_DAYS = 30        # auto-refresh historical archive after this many days
FORECAST_STALE_HOURS = 6       # auto-refresh forecast tail after this many hours

_DAILY_METRICS = ",".join([
    "precipitation_sum",
    "temperature_2m_max",
    "temperature_2m_min",
    "wind_speed_10m_max",
    "sunshine_duration",
])


def _safe_dec(value, digits: int = 2) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(round(float(value), digits)))
    except (TypeError, ValueError):
        return None


def _aggregate_monthly(dates: list[str], series: dict) -> dict:
    """series = {'precipitation_sum': [...], 'temperature_2m_max': [...], ...}"""
    buckets: dict[tuple[int, int], dict] = defaultdict(lambda: {
        "precip": [], "tmax": [], "tmin": [], "wmax": [], "sun_s": [],
    })
    for idx, iso_day in enumerate(dates):
        try:
            d = date.fromisoformat(iso_day)
        except ValueError:
            continue
        key = (d.year, d.month)
        b = buckets[key]
        for src, dst in [
            ("precipitation_sum", "precip"),
            ("temperature_2m_max", "tmax"),
            ("temperature_2m_min", "tmin"),
            ("wind_speed_10m_max", "wmax"),
            ("sunshine_duration", "sun_s"),
        ]:
            arr = series.get(src) or []
            if idx < len(arr) and arr[idx] is not None:
                b[dst].append(arr[idx])

    out = {}
    for key, b in buckets.items():
        days = max(len(b["tmax"]) or 0, len(b["precip"]) or 0, 1)
        sum_precip = sum(b["precip"]) if b["precip"] else None
        avg_tmax = sum(b["tmax"]) / len(b["tmax"]) if b["tmax"] else None
        avg_tmin = sum(b["tmin"]) / len(b["tmin"]) if b["tmin"] else None
        avg_wmax = sum(b["wmax"]) / len(b["wmax"]) if b["wmax"] else None
        sun_hours = (sum(b["sun_s"]) / 3600.0) if b["sun_s"] else None
        out[key] = {
            "precip_mm_sum": _safe_dec(sum_precip, 2),
            "temp_max_avg_c": _safe_dec(avg_tmax, 2),
            "temp_min_avg_c": _safe_dec(avg_tmin, 2),
            "wind_max_avg_kph": _safe_dec(avg_wmax, 2),
            "sunshine_hours_sum": _safe_dec(sun_hours, 1),
            "days_sampled": days,
        }
    return out


def fetch_archive_for_farm(farm, years: int = DEFAULT_YEARS) -> dict | None:
    if farm.latitude is None or farm.longitude is None:
        return None
    today = date.today()
    end_date = today - timedelta(days=1)  # archive lags ~1 día
    start_date = date(end_date.year - years + 1, 1, 1)
    try:
        r = requests.get(
            ARCHIVE_URL,
            params={
                "latitude": float(farm.latitude),
                "longitude": float(farm.longitude),
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
                "daily": _DAILY_METRICS,
                "timezone": "auto",
            },
            timeout=HTTP_TIMEOUT,
        )
        r.raise_for_status()
        body = r.json()
    except (requests.RequestException, ValueError):
        return None
    daily = body.get("daily") or {}
    return _aggregate_monthly(daily.get("time") or [], daily)


def refresh_farm_climate_history(farm, years: int = DEFAULT_YEARS) -> int:
    """Fetch + upsert. Retorna cantidad de meses actualizados."""
    from .models import FarmClimateMonthly

    monthly = fetch_archive_for_farm(farm, years=years)
    if not monthly:
        return 0
    count = 0
    for (year, month), values in monthly.items():
        FarmClimateMonthly.objects.update_or_create(
            farm=farm,
            year=year,
            month=month,
            defaults=values,
        )
        count += 1
    return count


def _fetch_forecast_from_openmeteo(farm, days: int) -> list[dict]:
    if farm.latitude is None or farm.longitude is None:
        return []
    try:
        r = requests.get(
            FORECAST_URL,
            params={
                "latitude": float(farm.latitude),
                "longitude": float(farm.longitude),
                "daily": _DAILY_METRICS,
                "forecast_days": days,
                "timezone": "auto",
            },
            timeout=HTTP_TIMEOUT,
        )
        r.raise_for_status()
        body = r.json()
    except (requests.RequestException, ValueError):
        return []
    daily = body.get("daily") or {}
    out = []
    times = daily.get("time") or []
    for i, iso_day in enumerate(times):
        sunshine_s = (daily.get("sunshine_duration") or [None])[i]
        out.append({
            "date": iso_day,
            "precip_mm": (daily.get("precipitation_sum") or [None])[i],
            "temp_max_c": (daily.get("temperature_2m_max") or [None])[i],
            "temp_min_c": (daily.get("temperature_2m_min") or [None])[i],
            "wind_max_kph": (daily.get("wind_speed_10m_max") or [None])[i],
            "sunshine_hours": (sunshine_s / 3600.0) if sunshine_s is not None else None,
        })
    return out


def refresh_forecast_tail(farm, days: int = 7) -> int:
    """Fetch + upsert en FarmWeatherForecast. Retorna número de días guardados."""
    from .models import FarmWeatherForecast

    rows = _fetch_forecast_from_openmeteo(farm, days=days)
    saved = 0
    for r in rows:
        try:
            d = date.fromisoformat(r["date"])
        except (ValueError, TypeError):
            continue
        FarmWeatherForecast.objects.update_or_create(
            farm=farm,
            forecast_date=d,
            defaults={
                "temp_min_c": _safe_dec(r.get("temp_min_c"), 1),
                "temp_max_c": _safe_dec(r.get("temp_max_c"), 1),
                "precipitation_mm": _safe_dec(r.get("precip_mm"), 2),
                "wind_kph": _safe_dec(r.get("wind_max_kph"), 1),
                "sunshine_hours": _safe_dec(r.get("sunshine_hours"), 2),
            },
        )
        saved += 1
    return saved


def get_forecast_tail(farm, days: int = 7) -> list[dict]:
    """Lee desde DB. Si el cache está vacío o stale, refresca primero."""
    from .models import FarmWeatherForecast

    today = date.today()
    qs = FarmWeatherForecast.objects.filter(
        farm=farm, forecast_date__gte=today, forecast_date__lte=today + timedelta(days=days - 1)
    ).order_by("forecast_date")

    stale = False
    if not qs.exists():
        stale = True
    else:
        newest = qs.aggregate(m=Max("fetched_at"))["m"]
        if newest and (timezone.now() - newest).total_seconds() > FORECAST_STALE_HOURS * 3600:
            stale = True

    if stale:
        refresh_forecast_tail(farm, days=days)
        qs = FarmWeatherForecast.objects.filter(
            farm=farm, forecast_date__gte=today, forecast_date__lte=today + timedelta(days=days - 1)
        ).order_by("forecast_date")

    out = []
    for row in qs:
        out.append({
            "date": row.forecast_date.isoformat(),
            "precip_mm": float(row.precipitation_mm) if row.precipitation_mm is not None else None,
            "temp_max_c": float(row.temp_max_c) if row.temp_max_c is not None else None,
            "temp_min_c": float(row.temp_min_c) if row.temp_min_c is not None else None,
            "wind_max_kph": float(row.wind_kph) if row.wind_kph is not None else None,
            "sunshine_hours": float(row.sunshine_hours) if row.sunshine_hours is not None else None,
        })
    return out


# Back-compat alias
fetch_forecast_tail = get_forecast_tail


def fetch_humidity_monthly(farm, years: int = DEFAULT_YEARS) -> dict | None:
    """Fetch on-demand monthly humidity averages from Open-Meteo.

    No DB cache (humedad es menos crítica). Devuelve {year: [{month, humidity_avg_pct}, ...]}.
    """
    if farm.latitude is None or farm.longitude is None:
        return None
    today = date.today()
    end_date = today - timedelta(days=1)
    start_date = date(end_date.year - years + 1, 1, 1)
    try:
        r = requests.get(
            ARCHIVE_URL,
            params={
                "latitude": float(farm.latitude),
                "longitude": float(farm.longitude),
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
                "hourly": "relative_humidity_2m",
                "timezone": "auto",
            },
            timeout=HTTP_TIMEOUT,
        )
        r.raise_for_status()
        body = r.json()
    except (requests.RequestException, ValueError):
        return None
    hourly = body.get("hourly") or {}
    times = hourly.get("time") or []
    values = hourly.get("relative_humidity_2m") or []
    buckets: dict[tuple[int, int], list[float]] = defaultdict(list)
    for idx, iso_dt in enumerate(times):
        try:
            d = date.fromisoformat(iso_dt.split("T")[0])
        except (ValueError, AttributeError):
            continue
        v = values[idx] if idx < len(values) else None
        if v is None:
            continue
        buckets[(d.year, d.month)].append(float(v))
    by_year: dict[int, list[dict]] = defaultdict(list)
    for (year, month), arr in sorted(buckets.items()):
        if not arr:
            continue
        avg = sum(arr) / len(arr)
        by_year[year].append({"month": month, "humidity_avg_pct": round(avg, 1)})
    return {
        "years": sorted(by_year.keys()),
        "monthly_by_year": {str(y): months for y, months in by_year.items()},
    }


def aggregate_harvest_monthly(farm, years: int = 5) -> dict:
    """Suma de cosecha (cajuelas) por mes/año de los últimos N años."""
    from .models import HarvestReport

    today = date.today()
    start = date(today.year - years + 1, 1, 1)
    reports = HarvestReport.objects.filter(
        farm=farm, report_date__gte=start
    ).values_list("report_date", "quantity")
    buckets: dict[tuple[int, int], float] = defaultdict(float)
    for d, q in reports:
        if q is None:
            continue
        buckets[(d.year, d.month)] += float(q)
    by_year: dict[int, list[dict]] = defaultdict(list)
    for (year, month), total in sorted(buckets.items()):
        by_year[year].append({"month": month, "harvest_total": round(total, 2)})
    return {
        "years": sorted(by_year.keys()),
        "monthly_by_year": {str(y): months for y, months in by_year.items()},
    }


def is_history_stale(farm) -> bool:
    from .models import FarmClimateMonthly

    last = (
        FarmClimateMonthly.objects.filter(farm=farm)
        .order_by("-last_synced_at")
        .values_list("last_synced_at", flat=True)
        .first()
    )
    if last is None:
        return True
    return (timezone.now() - last).days > HISTORY_STALE_DAYS


def serialize_history(farm) -> dict:
    from .models import FarmClimateMonthly

    rows = list(
        FarmClimateMonthly.objects.filter(farm=farm).order_by("year", "month")
    )
    by_year: dict[int, list[dict]] = defaultdict(list)
    for r in rows:
        by_year[r.year].append({
            "month": r.month,
            "precip_mm_sum": float(r.precip_mm_sum) if r.precip_mm_sum is not None else None,
            "temp_max_avg_c": float(r.temp_max_avg_c) if r.temp_max_avg_c is not None else None,
            "temp_min_avg_c": float(r.temp_min_avg_c) if r.temp_min_avg_c is not None else None,
            "wind_max_avg_kph": float(r.wind_max_avg_kph) if r.wind_max_avg_kph is not None else None,
            "sunshine_hours_sum": float(r.sunshine_hours_sum) if r.sunshine_hours_sum is not None else None,
            "days_sampled": r.days_sampled,
        })
    return {
        "farm": {
            "id": farm.id,
            "name": farm.name,
            "latitude": float(farm.latitude) if farm.latitude is not None else None,
            "longitude": float(farm.longitude) if farm.longitude is not None else None,
        },
        "years": sorted(by_year.keys()),
        "monthly_by_year": {str(y): months for y, months in by_year.items()},
    }
