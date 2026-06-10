from __future__ import annotations

import os
from decimal import Decimal

import requests


def _stringify(value) -> str:
    if value in (None, ""):
        return ""
    if isinstance(value, Decimal):
        return str(value)
    return str(value)


def _document_excerpt(text: str, limit: int = 1400) -> str:
    cleaned = " ".join((text or "").split())
    return cleaned[:limit]


def call_host_agronomy_agent(
    *,
    farm,
    farm_tags: list | None = None,
    prompt: str,
    crop_records: list,
    selected_record,
    forecasts: list,
    recommendations: list[dict],
    documents: list,
    plant_data_gaps: list[dict] | None = None,
) -> dict | None:
    agent_url = (os.environ.get("AGRONOMY_AGENT_URL") or "").strip()
    api_key = (os.environ.get("AGRONOMY_AGENT_API_KEY") or "").strip()
    if not agent_url or not api_key:
        return None

    organization = getattr(farm, "organization", None)
    timeout_seconds = float(os.environ.get("AGRONOMY_AGENT_TIMEOUT", "45"))
    payload = {
        "org_id": getattr(organization, "id", None) or f"farm-{farm.id}",
        "org_name": getattr(organization, "name", "") or farm.name,
        "prompt": prompt,
        "farm": {
            "id": farm.id,
            "name": farm.name,
            "location": farm.location,
            "description": (farm.description or "").strip(),
            "elevation": _stringify(farm.elevation),
            "size_m2": _stringify(farm.size),
            "plant_count": farm.plant_count,
            "latitude": _stringify(farm.latitude),
            "longitude": _stringify(farm.longitude),
            "current_temp_c": _stringify(farm.climate_temp_c),
            "current_humidity": farm.climate_humidity,
            "current_precip_mm": _stringify(farm.climate_precip_mm),
            "tags": {tag.key: tag.value for tag in (farm_tags or [])},
        },
        "selected_crop_record": (
            {
                "id": selected_record.id,
                "crop_name": selected_record.crop_name,
                "species_name": selected_record.species_name,
                "variety_name": selected_record.variety_name,
                "phenological_stage": selected_record.phenological_stage,
                "health_status": selected_record.health_status,
                "location_detail": selected_record.location_detail,
                "last_pruning_date": (
                    selected_record.last_pruning_date.isoformat()
                    if selected_record.last_pruning_date
                    else ""
                ),
                "last_fertilization_date": (
                    selected_record.last_fertilization_date.isoformat()
                    if selected_record.last_fertilization_date
                    else ""
                ),
                "soil_notes": (selected_record.soil_notes or "").strip(),
                "size_m2": _stringify(selected_record.size),
            }
            if selected_record is not None
            else None
        ),
        "crop_records": [
            {
                "id": record.id,
                "crop_name": record.crop_name,
                "species_name": record.species_name,
                "variety_name": record.variety_name,
                "phenological_stage": record.phenological_stage,
                "health_status": record.health_status,
                "location_detail": record.location_detail,
                "soil_notes": (record.soil_notes or "").strip(),
                "size_m2": _stringify(record.size),
            }
            for record in crop_records[:12]
        ],
        "forecast": [
            {
                "date": forecast.forecast_date.isoformat(),
                "temp_min_c": _stringify(forecast.temp_min_c),
                "temp_max_c": _stringify(forecast.temp_max_c),
                "precipitation_mm": _stringify(forecast.precipitation_mm),
                "wind_kph": _stringify(forecast.wind_kph),
                "weather_code": forecast.weather_code,
            }
            for forecast in forecasts[:7]
        ],
        "filtered_recommendations": recommendations[:8],
        "plant_data_gaps": plant_data_gaps or [],
        "source_documents": [
            {
                "title": document.title,
                "source_name": document.source_name,
                "source_url": document.source_url,
                "summary": document.summary,
                "excerpt": _document_excerpt(document.extracted_text),
            }
            for document in documents[:4]
        ],
    }

    try:
        response = requests.post(
            agent_url,
            headers={
                "content-type": "application/json",
                "x-internal-api-key": api_key,
            },
            json=payload,
            timeout=timeout_seconds,
        )
        response.raise_for_status()
        body = response.json()
    except (requests.RequestException, ValueError) as error:
        return {
            "ok": False,
            "error": str(error),
        }

    return {
        "ok": bool(body.get("ok")),
        "answer_text": (body.get("answer_text") or "").strip(),
        "session_id": body.get("session_id"),
        "session_key": body.get("session_key"),
        "resumed": body.get("resumed"),
        "model": body.get("model"),
    }
