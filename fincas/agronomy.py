from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal
from html import unescape
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from urllib.parse import urlencode

from django.core.files.base import ContentFile
from django.utils import timezone
from pypdf import PdfReader
import requests

from .agronomy_host_agent import call_host_agronomy_agent
from .models import (
    AgronomyDocument,
    AgronomyRecommendation,
    CropRecord,
    DEFAULT_AGRONOMY_LIBRARY_NAME,
    Farm,
    FarmWeatherForecast,
    Task,
)


class _VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip_tags = {"script", "style", "noscript"}
        self._stack: list[str] = []
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        self._stack.append(tag.lower())

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        for index in range(len(self._stack) - 1, -1, -1):
            if self._stack[index] == lowered:
                del self._stack[index]
                break

    def handle_data(self, data: str) -> None:
        if any(tag in self._skip_tags for tag in self._stack):
            return
        cleaned = " ".join(data.split())
        if cleaned:
            self._chunks.append(cleaned)

    def text(self) -> str:
        return "\n".join(self._chunks)


def _fetch_bytes(url: str) -> tuple[bytes, str]:
    request_kwargs = {
        "headers": {"User-Agent": "MiFinca Agronomo/1.0"},
        "timeout": 20,
    }
    try:
        response = requests.get(url, **request_kwargs)
    except requests.exceptions.SSLError:
        # Algunas fuentes publicas mantienen cadenas TLS incompletas; degradamos solo la descarga documental.
        response = requests.get(url, verify=False, **request_kwargs)
    response.raise_for_status()
    return response.content, response.headers.get("content-type", "application/octet-stream").split(";")[0]


def _guess_extension(url: str, content_type: str) -> str:
    lowered_url = url.lower()
    if lowered_url.endswith(".pdf") or content_type == "application/pdf":
        return ".pdf"
    if lowered_url.endswith(".txt") or content_type.startswith("text/plain"):
        return ".txt"
    return ".html"


def _slugify_filename(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return normalized or "documento"


def _extract_html_text(raw_content: bytes) -> str:
    parser = _VisibleTextParser()
    parser.feed(raw_content.decode("utf-8", errors="ignore"))
    text = parser.text()
    return unescape(re.sub(r"\n{3,}", "\n\n", text)).strip()


def _extract_pdf_text(raw_content: bytes) -> str:
    reader = PdfReader(BytesIO(raw_content))
    chunks: list[str] = []
    for page in reader.pages:
        page_text = page.extract_text() or ""
        page_text = re.sub(r"[ \t]+", " ", page_text)
        page_text = re.sub(r"\n{3,}", "\n\n", page_text)
        if page_text.strip():
            chunks.append(page_text.strip())
    return "\n\n".join(chunks)


def _extract_document_text(raw_content: bytes, url: str, content_type: str) -> str:
    extension = _guess_extension(url, content_type)
    if extension == ".pdf":
        return _extract_pdf_text(raw_content)
    return _extract_html_text(raw_content)


def coffee_document_sources() -> list[dict]:
    return [
        {
            "crop": "cafe",
            "title": "Variedades del Cafe",
            "topic": "variedades",
            "source_name": "Cenicafe",
            "source_url": "https://biblioteca.cenicafe.org/bitstream/10778/4278/1/11-29.pdf",
            "country": "Colombia",
            "summary": (
                "Documento de referencia sobre variedades de cafe y criterios agronomicos "
                "utiles para identificar especie, variedad y adaptacion."
            ),
        },
        {
            "crop": "cafe",
            "title": "Plagas del cafe",
            "topic": "plagas",
            "source_name": "Cenicafe",
            "source_url": "https://biblioteca.cenicafe.org/bitstream/10778/4340/1/cenbook-0026_24.pdf",
            "country": "Colombia",
            "summary": (
                "Manual tecnico sobre plagas del cafe, incluido monitoreo y factores "
                "climaticos que afectan el riesgo sanitario."
            ),
        },
        {
            "crop": "cafe",
            "title": "Catalogo de variedades de cafe",
            "topic": "variedades",
            "source_name": "World Coffee Research",
            "source_url": "https://varieties.worldcoffeeresearch.org/",
            "country": "Global",
            "summary": (
                "Catalogo de variedades de cafe para consultar especie, nombre varietal "
                "y atributos agronomicos generales."
            ),
        },
        {
            "crop": "cafe",
            "title": "CafeClima",
            "topic": "clima",
            "source_name": "World Coffee Research",
            "source_url": "https://worldcoffeeresearch.org/resources/cafeclima",
            "country": "Global",
            "summary": (
                "Recurso orientado a decisiones climaticas y renovacion productiva "
                "segun escenarios de adaptacion del cultivo de cafe."
            ),
        },
        {
            "crop": "cafe",
            "title": "CR-CAFE y alertas tecnicas",
            "topic": "alertas",
            "source_name": "ICAFE",
            "source_url": "https://www.icafe.cr/actualizacion-crcafe/index.php",
            "country": "Costa Rica",
            "summary": (
                "Portal tecnico de ICAFE con informacion y alertas utiles para el "
                "seguimiento del cafe en Costa Rica."
            ),
        },
    ]


def sync_coffee_documents() -> list[AgronomyDocument]:
    synced_documents: list[AgronomyDocument] = []
    for source in coffee_document_sources():
        raw_content, content_type = _fetch_bytes(source["source_url"])
        text = _extract_document_text(raw_content, source["source_url"], content_type)
        document, _ = AgronomyDocument.objects.get_or_create(
            source_url=source["source_url"],
            defaults={
                "library_name": DEFAULT_AGRONOMY_LIBRARY_NAME,
                "crop": source["crop"],
                "title": source["title"],
                "topic": source["topic"],
                "source_name": source["source_name"],
                "country": source["country"],
                "summary": source["summary"],
            },
        )
        document.library_name = DEFAULT_AGRONOMY_LIBRARY_NAME
        document.crop = source["crop"]
        document.title = source["title"]
        document.topic = source["topic"]
        document.source_name = source["source_name"]
        document.country = source["country"]
        document.content_type = content_type
        document.summary = source["summary"]
        document.extracted_text = text[:150000]

        extension = _guess_extension(source["source_url"], content_type)
        filename = f"{_slugify_filename(document.source_name)}-{_slugify_filename(document.title)}{extension}"
        document.file.save(
            str(Path("agronomy_docs") / filename),
            ContentFile(raw_content),
            save=False,
        )
        document.save()
        synced_documents.append(document)
    return synced_documents


def fetch_weather_forecast(latitude: Decimal, longitude: Decimal, days: int = 7) -> list[dict]:
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "daily": (
            "weather_code,temperature_2m_max,temperature_2m_min,"
            "precipitation_sum,wind_speed_10m_max"
        ),
        "wind_speed_unit": "kmh",
        "forecast_days": max(days, 1),
        "timezone": "auto",
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urlencode(params)
    raw_content, _ = _fetch_bytes(url)
    payload = __import__("json").loads(raw_content.decode("utf-8"))
    daily = payload.get("daily") or {}
    dates = daily.get("time") or []
    forecasts = []
    for index, day_value in enumerate(dates):
        forecasts.append(
            {
                "forecast_date": date.fromisoformat(day_value),
                "temp_max_c": _decimal_or_none((daily.get("temperature_2m_max") or [None])[index]),
                "temp_min_c": _decimal_or_none((daily.get("temperature_2m_min") or [None])[index]),
                "precipitation_mm": _decimal_or_none((daily.get("precipitation_sum") or [None])[index]),
                "wind_kph": _decimal_or_none((daily.get("wind_speed_10m_max") or [None])[index]),
                "weather_code": _int_or_none((daily.get("weather_code") or [None])[index]),
            }
        )
    return forecasts


def _decimal_or_none(value) -> Decimal | None:
    if value in (None, ""):
        return None
    return Decimal(str(value))


def _int_or_none(value) -> int | None:
    if value in (None, ""):
        return None
    return int(value)


def refresh_farm_forecasts(farm: Farm, days: int = 7) -> list[FarmWeatherForecast]:
    if farm.latitude is None or farm.longitude is None:
        return []

    forecast_rows = fetch_weather_forecast(farm.latitude, farm.longitude, days=days)
    refreshed = []
    for row in forecast_rows:
        forecast, _ = FarmWeatherForecast.objects.update_or_create(
            farm=farm,
            forecast_date=row["forecast_date"],
            defaults={
                "temp_min_c": row["temp_min_c"],
                "temp_max_c": row["temp_max_c"],
                "precipitation_mm": row["precipitation_mm"],
                "wind_kph": row["wind_kph"],
                "weather_code": row["weather_code"],
            },
        )
        refreshed.append(forecast)
    return refreshed


def _tokenize(value: str) -> set[str]:
    return {token for token in re.findall(r"[a-z0-9]+", value.lower()) if len(token) > 2}


def _normalize_match_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value or "")
    ascii_text = "".join(char for char in normalized if not unicodedata.combining(char))
    return ascii_text.casefold()


def _record_is_coffee(record: CropRecord | None) -> bool:
    if record is None:
        return False
    haystack = _normalize_match_text(
        " ".join(
            [
                record.crop_name,
                record.species_name,
                record.variety_name,
                record.get_category_display(),
            ]
        )
    )
    return any(token in haystack for token in ("cafe", "cafeto", "coffee", "coffea"))


def _crop_context_label(
    selected_record: CropRecord | None,
    crop_records: list[CropRecord],
) -> str:
    if selected_record is not None:
        return selected_record.display_name or selected_record.get_category_display().lower()
    labels: list[str] = []
    seen: set[str] = set()
    for record in crop_records:
        label = (record.display_name or record.get_category_display()).strip()
        if not label:
            continue
        key = label.casefold()
        if key in seen:
            continue
        seen.add(key)
        labels.append(label)
        if len(labels) == 3:
            break
    if labels:
        return ", ".join(labels)
    return "registros de plantas o cultivos"


def _score_document(document: AgronomyDocument, prompt_tokens: set[str], crop_tokens: set[str]) -> int:
    haystack = " ".join(
        [
            document.title,
            document.topic,
            document.source_name,
            document.summary,
            document.extracted_text[:5000],
        ]
    ).lower()
    haystack_tokens = _tokenize(haystack)
    return len(prompt_tokens & haystack_tokens) * 3 + len(crop_tokens & haystack_tokens)


def get_relevant_documents(
    prompt: str,
    crop_name: str = "cafe",
    *,
    library_name: str | None = None,
    limit: int = 3,
) -> list[AgronomyDocument]:
    prompt_tokens = _tokenize(prompt)
    crop_tokens = _tokenize(crop_name)
    queryset = AgronomyDocument.objects.all()
    if library_name:
        queryset = queryset.filter(library_name__iexact=library_name)
    else:
        queryset = queryset.filter(crop__iexact=crop_name)
    documents = list(queryset)
    ranked = sorted(
        documents,
        key=lambda document: (_score_document(document, prompt_tokens, crop_tokens), document.id),
        reverse=True,
    )
    return ranked[:limit]


def _days_since(reference_date: date | None) -> int | None:
    if reference_date is None:
        return None
    return (timezone.localdate() - reference_date).days


def _next_day(offset: int) -> date:
    return timezone.localdate() + timedelta(days=offset)


def _is_blank(value) -> bool:
    return value is None or str(value).strip() == ""


def describe_crop_record_data_gaps(record: CropRecord | None) -> list[dict]:
    if record is None:
        return []

    gaps: list[dict] = []

    def add(field: str, label: str, how_to_find: str) -> None:
        gaps.append(
            {
                "field": field,
                "label": label,
                "how_to_find": how_to_find,
            }
        )

    if _is_blank(record.species_name):
        add(
            "species_name",
            "Especie",
            "Revisar factura, vivero, etiqueta de siembra o validar con un tecnico en campo.",
        )
    if _is_blank(record.variety_name):
        add(
            "variety_name",
            "Variedad",
            "Comparar con registros de compra, mapa de siembra o catalogo varietal antes de asumirla.",
        )
    if _is_blank(record.phenological_stage):
        add(
            "phenological_stage",
            "Etapa fenologica",
            "Observar brotes, floracion, llenado de fruto o cosecha y actualizar el registro.",
        )
    if _is_blank(record.shade_level):
        add(
            "shade_level",
            "Nivel de sombra",
            "Estimar cobertura de sombra en campo o con foto/mapa del lote.",
        )
    if (
        _is_blank(record.health_status)
        or record.health_status == CropRecord.HealthStatus.SIN_REGISTRO
    ):
        add(
            "health_status",
            "Estado sanitario",
            "Hacer una inspeccion visual de hojas, frutos y tallos para registrar plagas, roya o estres.",
        )
    if record.size is None:
        add(
            "size",
            "Tamano o area",
            "Medir el area del lote con mapa, GPS o croquis para estimar superficie manejada.",
        )
    if not record.quantity:
        add(
            "quantity",
            "Cantidad de plantas",
            "Contar plantas por surco o usar una muestra representativa para estimar el total.",
        )
    if _is_blank(record.soil_notes):
        add(
            "soil_notes",
            "Notas de suelo",
            "Registrar textura, drenaje, compactacion visible o resultado de analisis de suelo.",
        )
    if record.last_pruning_date is None:
        add(
            "last_pruning_date",
            "Ultima poda",
            "Confirmar con bitacoras de campo o encargado cuando fue la ultima labor de poda.",
        )
    if record.last_fertilization_date is None:
        add(
            "last_fertilization_date",
            "Ultima fertilizacion",
            "Revisar facturas, bitacoras o inventario de insumos para ubicar la ultima aplicacion.",
        )
    if record.latitude is None or record.longitude is None:
        add(
            "coordinates",
            "Punto en mapa",
            "Marcar la ubicacion del lote o arbol en el mapa para cruzarlo con clima y recorridos.",
        )
    return gaps


def prompt_with_crop_record_data_gaps(
    prompt: str,
    record: CropRecord | None,
) -> tuple[str, list[dict]]:
    base_prompt = (prompt or "").strip()
    gaps = describe_crop_record_data_gaps(record)
    lowered = base_prompt.lower()
    if (
        not gaps
        or "datos que no conocemos" in lowered
        or "datos de la planta que no sabemos" in lowered
        or "datos de la planta que no conocemos" in lowered
    ):
        return base_prompt, gaps

    lines = []
    if base_prompt:
        lines.append(base_prompt)
        lines.append("")
    lines.append("Datos de la planta que no sabemos o estan incompletos:")
    for gap in gaps:
        lines.append(f"- {gap['label']}: {gap['how_to_find']}")
    lines.append(
        "Toma estos datos como desconocidos: no los inventes. Si hacen falta "
        "para decidir una labor, recomienda como medirlos o confirmarlos antes "
        "de crear la tarea."
    )
    return "\n".join(lines), gaps


def _append_recommendation(
    bucket: list[dict],
    *,
    title: str,
    description: str,
    reasoning: str,
    scheduled_offset: int,
    due_offset: int,
    confidence: float,
    category: str,
    source_documents: list[AgronomyDocument],
    factors: list[str],
) -> None:
    bucket.append(
        {
            "title": title,
            "description": description,
            "reasoning": reasoning,
            "scheduled_date": _next_day(scheduled_offset).isoformat(),
            "due_date": _next_day(due_offset).isoformat(),
            "confidence": round(confidence, 2),
            "category": category,
            "factors": factors,
            "source_documents": [
                {
                    "id": document.id,
                    "library_name": document.library_name,
                    "title": document.title,
                    "source_name": document.source_name,
                    "source_url": document.source_url,
                    "file_url": document.file.url if document.file else "",
                }
                for document in source_documents
            ],
        }
    )


def build_agronomy_recommendation(
    *,
    farm: Farm,
    prompt: str,
    user=None,
    crop_record: CropRecord | None = None,
    library_name: str | None = None,
    document_ids: list[int] | None = None,
) -> AgronomyRecommendation:
    forecasts = refresh_farm_forecasts(farm, days=7)
    crop_records = list(
        CropRecord.objects.filter(farm=farm).order_by("planting_date", "id")
    )
    selected_record = crop_record or (crop_records[0] if crop_records else None)
    prompt_for_agent, plant_data_gaps = prompt_with_crop_record_data_gaps(
        prompt,
        crop_record,
    )
    selected_crop_name = _crop_context_label(selected_record, crop_records)
    has_coffee_context = any(_record_is_coffee(record) for record in crop_records)
    if document_ids is not None:
        documents = list(AgronomyDocument.objects.filter(id__in=document_ids).order_by("id"))
    else:
        documents = get_relevant_documents(
            prompt_for_agent or selected_crop_name,
            crop_name=selected_crop_name,
            library_name=library_name,
            limit=3,
        )

    current_temp = float(farm.climate_temp_c or 0)
    current_humidity = int(farm.climate_humidity or 0)
    elevation = float(farm.elevation or 0)
    next_three_days = forecasts[:3]
    rain_next_three_days = float(
        sum(float(item.precipitation_mm or 0) for item in next_three_days)
    )
    max_wind = max((float(item.wind_kph or 0) for item in forecasts), default=0)

    recommendations: list[dict] = []
    doc_by_topic = {}
    for document in documents:
        doc_by_topic.setdefault(document.topic, []).append(document)
    fallback_docs = documents[:1]

    if farm.latitude is None or farm.longitude is None:
        _append_recommendation(
            recommendations,
            title="Completar georreferenciacion de la finca",
            description=(
                "Registra latitud y longitud para mejorar pronostico, altura "
                "y tareas automaticas del agente agronomo."
            ),
            reasoning="Sin coordenadas el agente no puede usar pronostico local confiable.",
            scheduled_offset=0,
            due_offset=2,
            confidence=0.98,
            category="datos",
            source_documents=fallback_docs,
            factors=["sin coordenadas"],
        )

    if not crop_records:
        _append_recommendation(
            recommendations,
            title="Registrar cultivos, arboles o plantas de la finca",
            description=(
                "Crea registros con categoria, especie, variedad si aplica, etapa "
                "fenologica y ubicacion dentro de la finca."
            ),
            reasoning="Sin registros de cultivo no hay suficiente contexto para recomendaciones finas.",
            scheduled_offset=0,
            due_offset=3,
            confidence=0.97,
            category="datos",
            source_documents=doc_by_topic.get("variedades", fallback_docs),
            factors=["sin registros de cultivo"],
        )

    if selected_record is not None:
        if not selected_record.species_name or not selected_record.variety_name:
            _append_recommendation(
                recommendations,
                title=f"Completar especie y variedad en {selected_record.location_detail}",
                description=(
                    "Actualiza el registro del cultivo con especie y variedad para "
                    "afinar recomendaciones por altitud, sanidad y manejo."
                ),
                reasoning="La variedad afecta tolerancia, riesgo y calendario de manejo.",
                scheduled_offset=0,
                due_offset=2,
                confidence=0.92,
                category="datos",
                source_documents=doc_by_topic.get("variedades", fallback_docs),
                factors=[
                    f"cultivo={selected_record.crop_name}",
                    f"especie={selected_record.species_name or 'pendiente'}",
                    f"variedad={selected_record.variety_name or 'pendiente'}",
                ],
            )

        if not selected_record.phenological_stage:
            _append_recommendation(
                recommendations,
                title=f"Registrar etapa fenologica en {selected_record.location_detail}",
                description=(
                    "Completa la etapa fenologica para priorizar mejor poda, nutricion "
                    "y monitoreo sanitario."
                ),
                reasoning="La etapa fenologica es clave para que el agente proponga labores oportunas.",
                scheduled_offset=0,
                due_offset=2,
                confidence=0.9,
                category="datos",
                source_documents=fallback_docs,
                factors=["etapa fenologica pendiente"],
            )

        if selected_record.health_status == CropRecord.HealthStatus.SIN_REGISTRO:
            description = (
                "Haz una inspeccion visual del lote y registra si hay broca, roya, "
                "estres hidrico o estado estable."
                if has_coffee_context
                else "Haz una inspeccion visual del lote y registra plagas, hongos, "
                "manchas, estres hidrico o estado estable."
            )
            _append_recommendation(
                recommendations,
                title=f"Levantar linea base sanitaria en {selected_record.location_detail}",
                description=description,
                reasoning="El estado sanitario actual es necesario para diferenciar prevencion de respuesta.",
                scheduled_offset=0,
                due_offset=1,
                confidence=0.88,
                category="sanidad",
                source_documents=doc_by_topic.get("plagas", fallback_docs),
                factors=["estado sanitario sin registro"],
            )

        days_since_planting = _days_since(selected_record.planting_date)
        if days_since_planting is not None and days_since_planting <= 120:
            _append_recommendation(
                recommendations,
                title=f"Revisar establecimiento de {selected_crop_name} en {selected_record.location_detail}",
                description=(
                    "Verifica prendimiento, resiembra, malezas y uniformidad en las "
                    "plantas jovenes del lote."
                ),
                reasoning="Las plantas jovenes requieren seguimiento cercano durante los primeros meses.",
                scheduled_offset=1,
                due_offset=3,
                confidence=0.84,
                category="establecimiento",
                source_documents=doc_by_topic.get("variedades", fallback_docs),
                factors=[f"dias_desde_siembra={days_since_planting}"],
            )

        days_since_fertilization = _days_since(selected_record.last_fertilization_date)
        if days_since_fertilization is None or days_since_fertilization >= 120:
            _append_recommendation(
                recommendations,
                title=f"Revisar plan nutricional de {selected_record.location_detail}",
                description=(
                    "Confirma fecha de ultima fertilizacion y define el siguiente paso "
                    "segun analisis de suelo, lluvia y etapa del cultivo."
                ),
                reasoning=(
                    "El historial nutricional esta desactualizado o ausente, asi que "
                    "conviene revisar antes de ejecutar labores."
                ),
                scheduled_offset=2,
                due_offset=5,
                confidence=0.78,
                category="nutricion",
                source_documents=fallback_docs,
                factors=[f"dias_desde_fertilizacion={days_since_fertilization or 'sin_dato'}"],
            )

    if rain_next_three_days >= 25:
        _append_recommendation(
            recommendations,
            title=f"Inspeccionar drenaje y sanidad en {farm.name}",
            description=(
                "Programa una revision de drenajes, escorrentia y focos de enfermedad "
                "antes y despues del pico de lluvia."
            ),
            reasoning="Se pronostica lluvia acumulada alta en los proximos tres dias.",
            scheduled_offset=0,
            due_offset=2,
            confidence=0.86,
            category="clima",
            source_documents=doc_by_topic.get("clima", doc_by_topic.get("alertas", fallback_docs)),
            factors=[f"lluvia_3_dias={rain_next_three_days:.1f}mm"],
        )

    if current_humidity >= 78 and 18 <= current_temp <= 24:
        title = (
            f"Monitorear roya en {farm.name}"
            if has_coffee_context
            else f"Monitorear riesgo sanitario por humedad en {farm.name}"
        )
        description = (
            "Realiza un muestreo sanitario focalizado en hojas y puntos sombreados "
            "para detectar signos tempranos de roya."
            if has_coffee_context
            else "Realiza una revision visual de hojas, tallos y zonas sombreadas "
            "para detectar hongos, manchas, pudriciones o estres por humedad."
        )
        _append_recommendation(
            recommendations,
            title=title,
            description=description,
            reasoning="La combinacion de humedad alta y temperatura templada eleva el riesgo sanitario.",
            scheduled_offset=1,
            due_offset=2,
            confidence=0.82,
            category="sanidad",
            source_documents=doc_by_topic.get("plagas", fallback_docs),
            factors=[f"humedad_actual={current_humidity}%", f"temperatura_actual={current_temp:.1f}C"],
        )

    if has_coffee_context and elevation and elevation <= 1400 and (rain_next_three_days >= 10 or current_temp >= 22):
        _append_recommendation(
            recommendations,
            title=f"Revisar presion de broca en {farm.name}",
            description=(
                "Programa un recorrido de muestreo para validar presencia de broca y "
                "actualiza el estado sanitario del lote."
            ),
            reasoning="La altitud media-baja junto con ambiente calido-humedo puede aumentar presion de broca.",
            scheduled_offset=1,
            due_offset=3,
            confidence=0.8,
            category="sanidad",
            source_documents=doc_by_topic.get("plagas", fallback_docs),
            factors=[f"altura={elevation:.0f}m", f"lluvia_3_dias={rain_next_three_days:.1f}mm"],
        )

    if max_wind >= 25:
        _append_recommendation(
            recommendations,
            title=f"Revisar sombra y estructuras en {farm.name}",
            description=(
                "Confirma anclajes, tutores, barreras y puntos expuestos ante el viento "
                "pronosticado para esta semana."
            ),
            reasoning="Se observa una velocidad maxima de viento relevante en el pronostico.",
            scheduled_offset=0,
            due_offset=2,
            confidence=0.76,
            category="clima",
            source_documents=doc_by_topic.get("clima", fallback_docs),
            factors=[f"viento_max={max_wind:.1f}kmh"],
        )

    if not recommendations:
        _append_recommendation(
            recommendations,
            title=f"Ronda tecnica de observacion en {farm.name}",
            description=(
                "Haz una ronda general para validar clima, estado sanitario y "
                "actualizacion de datos agronomicos del lote."
            ),
            reasoning="No se detectaron gatillos fuertes; conviene mantener una observacion regular.",
            scheduled_offset=1,
            due_offset=4,
            confidence=0.7,
            category="seguimiento",
            source_documents=fallback_docs,
            factors=["seguimiento preventivo"],
        )

    answer_text = (
        f"Analice la finca {farm.name} con altura {farm.elevation or '-'} m, "
        f"temperatura actual {farm.climate_temp_c or '-'} C y humedad {farm.climate_humidity or '-'}%. "
        f"Genere {len(recommendations)} tarea(s) sugerida(s) para {selected_crop_name} "
        f"usando clima, altura, registros disponibles"
        f"{' y documentacion seleccionada' if documents else ''}."
    )
    if plant_data_gaps:
        labels = ", ".join(gap["label"] for gap in plant_data_gaps[:5])
        answer_text += (
            f" La planta tiene datos incompletos ({labels}); las recomendaciones "
            "deben tratarlos como desconocidos y explicar como verificarlos."
        )
    supporting_context = {
        "farm": {
            "id": farm.id,
            "name": farm.name,
            "elevation": str(farm.elevation or ""),
            "latitude": str(farm.latitude or ""),
            "longitude": str(farm.longitude or ""),
            "current_temp_c": str(farm.climate_temp_c or ""),
            "current_humidity": farm.climate_humidity,
        },
        "prompt": prompt_for_agent,
        "user_prompt": prompt,
        "plant_data_gaps": plant_data_gaps,
        "crop_record_ids": [record.id for record in crop_records],
        "document_ids": [document.id for document in documents],
        "forecast": [
            {
                "date": forecast.forecast_date.isoformat(),
                "temp_min_c": str(forecast.temp_min_c or ""),
                "temp_max_c": str(forecast.temp_max_c or ""),
                "precipitation_mm": str(forecast.precipitation_mm or ""),
                "wind_kph": str(forecast.wind_kph or ""),
                "weather_code": forecast.weather_code,
            }
            for forecast in forecasts
        ],
    }

    farm_tags = list(farm.tag_pairs.all())
    host_agent_response = call_host_agronomy_agent(
        farm=farm,
        farm_tags=farm_tags,
        prompt=prompt_for_agent,
        crop_records=crop_records,
        selected_record=selected_record,
        forecasts=forecasts,
        recommendations=recommendations,
        documents=documents,
        plant_data_gaps=plant_data_gaps,
    )
    if host_agent_response:
        supporting_context["host_agent"] = host_agent_response
        if host_agent_response.get("ok") and host_agent_response.get("answer_text"):
            answer_text = host_agent_response["answer_text"]

    return AgronomyRecommendation.objects.create(
        farm=farm,
        crop_record=selected_record,
        created_by=user,
        prompt=prompt_for_agent,
        answer_text=answer_text,
        recommendation_data=recommendations,
        supporting_context=supporting_context,
    )


def apply_agronomy_recommendation(
    recommendation: AgronomyRecommendation,
    *,
    selected_indexes: list[int] | None = None,
) -> tuple[list[Task], list[str]]:
    selected = recommendation.recommendation_data
    if selected_indexes is not None:
        selected = [
            item
            for index, item in enumerate(recommendation.recommendation_data)
            if index in set(selected_indexes)
        ]

    created_tasks: list[Task] = []
    skipped_titles: list[str] = []
    for item in selected:
        title = (item.get("title") or "").strip()
        scheduled_date_raw = item.get("scheduled_date")
        due_date_raw = item.get("due_date")
        scheduled_date = (
            date.fromisoformat(scheduled_date_raw)
            if isinstance(scheduled_date_raw, str) and scheduled_date_raw
            else None
        )
        due_date = (
            date.fromisoformat(due_date_raw)
            if isinstance(due_date_raw, str) and due_date_raw
            else None
        )
        duplicate_exists = Task.objects.filter(
            farm=recommendation.farm,
            title=title,
            scheduled_date=scheduled_date,
        ).exclude(status__name__iexact="Listo").exists()
        if duplicate_exists:
            skipped_titles.append(title)
            continue

        task = Task.objects.create(
            title=title,
            description=(
                f"{item.get('description', '').strip()}\n\n"
                f"Motivo agronomico: {item.get('reasoning', '').strip()}\n"
                f"Confianza: {item.get('confidence', 0)}"
            ).strip(),
            due_date=due_date or None,
            scheduled_date=scheduled_date or None,
            farm=recommendation.farm,
        )
        created_tasks.append(task)

    recommendation.applied_task_ids = [task.id for task in created_tasks]
    if created_tasks and skipped_titles:
        recommendation.status = AgronomyRecommendation.RecommendationStatus.PARTIAL
    elif created_tasks:
        recommendation.status = AgronomyRecommendation.RecommendationStatus.APPLIED
    else:
        recommendation.status = AgronomyRecommendation.RecommendationStatus.DISMISSED
    recommendation.applied_at = timezone.now()
    recommendation.save(update_fields=["applied_task_ids", "status", "applied_at"])
    return created_tasks, skipped_titles
