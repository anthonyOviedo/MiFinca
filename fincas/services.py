import json
import logging
from decimal import Decimal
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.utils import timezone

logger = logging.getLogger(__name__)


def _fetch_json(url: str) -> dict:
    request = Request(url, headers={"User-Agent": "MiFinca/1.0"})
    with urlopen(request, timeout=8) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_elevation(latitude: Decimal, longitude: Decimal) -> Decimal | None:
    url = (
        "https://api.open-meteo.com/v1/elevation?"
        + urlencode({"latitude": latitude, "longitude": longitude})
    )
    data = _fetch_json(url)
    elevation = data.get("elevation")
    if isinstance(elevation, list) and elevation:
        return Decimal(str(elevation[0]))
    if isinstance(elevation, (int, float, str)):
        return Decimal(str(elevation))
    return None


def fetch_weather(latitude: Decimal, longitude: Decimal) -> dict:
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,weather_code",
        "wind_speed_unit": "kmh",
        "timezone": "auto",
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urlencode(params)
    data = _fetch_json(url)
    current = data.get("current") or data.get("current_weather") or {}
    result = {}
    if "temperature_2m" in current:
        result["temperature"] = Decimal(str(current["temperature_2m"]))
    elif "temperature" in current:
        result["temperature"] = Decimal(str(current["temperature"]))
    if "relative_humidity_2m" in current:
        result["humidity"] = int(current["relative_humidity_2m"])
    if "precipitation" in current:
        result["precipitation"] = Decimal(str(current["precipitation"]))
    if "wind_speed_10m" in current:
        result["wind_speed"] = Decimal(str(current["wind_speed_10m"]))
    elif "windspeed" in current:
        result["wind_speed"] = Decimal(str(current["windspeed"]))
    if "weather_code" in current:
        result["weather_code"] = int(current["weather_code"])
    elif "weathercode" in current:
        result["weather_code"] = int(current["weathercode"])
    return result


def update_farm_geodata(farm) -> None:
    if farm.latitude is None or farm.longitude is None:
        return

    try:
        elevation = fetch_elevation(farm.latitude, farm.longitude)
    except Exception:
        logger.warning("update_farm_geodata: elevation fetch failed for farm %s", farm.pk, exc_info=True)
        elevation = None

    try:
        weather = fetch_weather(farm.latitude, farm.longitude)
    except Exception:
        logger.warning("update_farm_geodata: weather fetch failed for farm %s", farm.pk, exc_info=True)
        weather = {}

    update_fields = []
    if elevation is not None:
        farm.elevation = elevation
        update_fields.append("elevation")

    if weather:
        if "temperature" in weather:
            farm.climate_temp_c = weather["temperature"]
            update_fields.append("climate_temp_c")
        if "humidity" in weather:
            farm.climate_humidity = weather["humidity"]
            update_fields.append("climate_humidity")
        if "precipitation" in weather:
            farm.climate_precip_mm = weather["precipitation"]
            update_fields.append("climate_precip_mm")
        if "wind_speed" in weather:
            farm.climate_wind_kph = weather["wind_speed"]
            update_fields.append("climate_wind_kph")
        farm.climate_updated_at = timezone.now()
        update_fields.append("climate_updated_at")

    if update_fields:
        farm.save(update_fields=update_fields)
