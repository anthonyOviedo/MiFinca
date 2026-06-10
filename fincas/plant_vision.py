"""Identificación de plantas por foto usando Claude (visión).

Llama al proxy de api_agents (`/v1/messages`, formato Anthropic) que reenvía a
Claude con un bloque de imagen. Devuelve sugerencias de campos para prellenar el
formulario de nueva planta. Si el proxy no está configurado o falla, devuelve un
resultado con `ok=False` y el llamador hace fallback a llenado manual.
"""

from __future__ import annotations

import base64
import json
import os
import re

import requests

from .models import CropRecord

# Valores válidos para mapear/validar lo que responde la IA.
CATEGORY_VALUES = {c.value for c in CropRecord.PlantCategory}
STAGE_VALUES = {c.value for c in CropRecord.PhenologicalStage}
HEALTH_VALUES = {c.value for c in CropRecord.HealthStatus}

_ALLOWED_MEDIA = {
    "image/jpeg": "image/jpeg",
    "image/jpg": "image/jpeg",
    "image/png": "image/png",
    "image/webp": "image/webp",
    "image/gif": "image/gif",
}

_PROMPT = """Eres un agrónomo experto en identificación de plantas de finca (café, frutales, hortalizas, ornamentales) en Costa Rica.

Pregunta del usuario: ¿Cuál es esta planta?

Analiza la foto de la planta y devuelve SOLO un objeto JSON válido (sin texto extra, sin markdown) con estas claves:
{
  "crop_name": "nombre común del cultivo/planta (ej. Café, Limón, Aguacate, Rosa)",
  "species_name": "especie si es identificable, si no cadena vacía",
  "variety_name": "variedad si es identificable, si no cadena vacía",
  "category": "uno de: planta, arbol, cultivo",
  "phenological_stage": "uno de: germinacion, crecimiento, floracion, fructificacion, cosecha, renovacion (o vacío si no es claro)",
  "health_status": "uno de: estable, observacion, alerta_broca, alerta_roya, estres_hidrico (o vacío si no se aprecia problema)",
  "confidence": "alta | media | baja",
  "notes": "observaciones breves visibles en la foto (sanidad, etapa, señales)"
}

Reglas:
- "category": usa "arbol" para árboles individuales (frutales, maderables), "planta" para plantas/arbustos individuales, "cultivo" para una siembra/lote.
- Si no puedes identificar algo, deja la cadena vacía; no inventes.
- Responde únicamente el JSON."""


def _cli_url() -> str:
    return (os.environ.get("CLI_AGENT_URL") or "").strip()


def _internal_key() -> str:
    return (os.environ.get("AGRONOMY_AGENT_API_KEY") or "").strip()


def vision_enabled() -> bool:
    # 1) API pública Pl@ntNet, 2) CLI de Claude (host, sin API key), 3) proxy.
    if (os.environ.get("PLANTNET_API_KEY") or "").strip():
        return True
    if _cli_url() and _internal_key():
        return True
    return bool(
        (os.environ.get("CLAUDE_PROXY_URL") or "").strip()
        and (os.environ.get("CLAUDE_PROXY_API_KEY") or "").strip()
    )


def _cli_generate(prompt: str, image_bytes: bytes | None = None, media_type: str | None = None) -> str | None:
    """Genera texto vía el agente CLI de api_agents (Claude Code en el host).

    Devuelve el texto de respuesta, o None si no está configurado o falla.
    """
    url = _cli_url()
    key = _internal_key()
    if not url or not key:
        return None
    timeout = float(os.environ.get("CLI_AGENT_TIMEOUT", "150"))
    payload: dict = {"prompt": prompt}
    if image_bytes is not None:
        payload["image_base64"] = base64.b64encode(image_bytes).decode("ascii")
        payload["media_type"] = _ALLOWED_MEDIA.get((media_type or "").lower().strip(), "image/jpeg")
    try:
        resp = requests.post(
            url,
            headers={"content-type": "application/json", "x-internal-api-key": key},
            json=payload,
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError):
        return None
    if not data.get("ok"):
        return None
    return data.get("text") or ""


# Opciones de objetivo del abono (deben coincidir con los chips del frontend).
OBJECTIVE_OPTIONS = [
    "Uso general",
    "Enraizamiento",
    "Frutal",
    "Crecimiento",
    "Fortalecimiento",
    "Floración",
]


def _heuristic_objective(fertilizer_type, n, p, k) -> tuple[str, str]:
    """Razona el objetivo probable a partir de la fórmula NPK (fallback sin IA)."""
    if fertilizer_type != "npk" or None in (n, p, k):
        return "Uso general", "Abono de mantenimiento general."
    spread = max(n, p, k) - min(n, p, k)
    if spread <= 2:
        return "Uso general", "Fórmula balanceada (N≈P≈K): nutrición general."
    mx = max(n, p, k)
    highs = {name for name, v in (("N", n), ("P", p), ("K", k)) if v == mx}
    if highs == {"N"}:
        return "Crecimiento", "Nitrógeno dominante: impulsa el crecimiento vegetativo."
    if highs == {"P"}:
        return "Enraizamiento", "Fósforo dominante: favorece raíces y el arranque."
    if highs == {"K"}:
        return "Fortalecimiento", "Potasio dominante: fortalece la planta y la calidad del fruto."
    if highs == {"P", "K"}:
        return "Frutal", "Fósforo y potasio altos: floración y llenado de fruto."
    if highs == {"N", "K"}:
        return "Fortalecimiento", "Nitrógeno y potasio: vigor y resistencia."
    if highs == {"N", "P"}:
        return "Crecimiento", "Nitrógeno y fósforo: desarrollo y establecimiento."
    return "Uso general", "Nutrición general."


def suggest_abono_objective(fertilizer_type, npk_n, npk_p, npk_k) -> dict:
    """Devuelve {objective, reason, source}. Siempre hay sugerencia (heurística si la IA falla)."""
    heur_obj, heur_reason = _heuristic_objective(fertilizer_type, npk_n, npk_p, npk_k)

    tipo = {"npk": "NPK", "organico": "orgánico", "general": "general"}.get(fertilizer_type, fertilizer_type or "general")
    npk_txt = (
        f"{npk_n}-{npk_p}-{npk_k}" if (fertilizer_type == "npk" and None not in (npk_n, npk_p, npk_k)) else "no especificada"
    )
    prompt = (
        "Eres agrónomo. Un productor acaba de abonar una planta de café/finca.\n"
        f"Tipo de abono: {tipo}. Composición N-P-K: {npk_txt}.\n"
        "Razona el objetivo MÁS probable detrás de esa abonada y elígelo SOLO de esta lista: "
        + ", ".join(OBJECTIVE_OPTIONS) + ".\n"
        "Responde SOLO un JSON: {\"objective\": \"<una opción exacta de la lista>\", \"reason\": \"<motivo breve, máx 12 palabras>\"}."
    )
    text = _cli_generate(prompt)
    if text:
        parsed = _extract_json(text) or {}
        obj = (str(parsed.get("objective") or "")).strip()
        match = next((o for o in OBJECTIVE_OPTIONS if o.lower() == obj.lower()), "")
        if match:
            reason = (str(parsed.get("reason") or "")).strip()[:120] or heur_reason
            return {"objective": match, "reason": reason, "source": "ia"}
    return {"objective": heur_obj, "reason": heur_reason, "source": "heuristica"}


def _coerce_choice(value, allowed: set[str]) -> str:
    v = (str(value or "")).strip().lower()
    return v if v in allowed else ""


def _extract_json(text: str) -> dict | None:
    if not text:
        return None
    # Intenta directo, luego busca el primer bloque {...}.
    for candidate in (text, *re.findall(r"\{.*\}", text, re.DOTALL)):
        try:
            data = json.loads(candidate)
            if isinstance(data, dict):
                return data
        except (ValueError, TypeError):
            continue
    return None


_EXT_BY_MEDIA = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/gif": "gif",
}


def plantnet_enabled() -> bool:
    return bool((os.environ.get("PLANTNET_API_KEY") or "").strip())


def identify_plant_with_plantnet(image_bytes: bytes, content_type: str) -> dict | None:
    """Identifica con la API pública Pl@ntNet. Devuelve suggestions o None.

    Pl@ntNet sólo identifica la especie (nombre científico + comunes); no infiere
    categoría/etapa/sanidad, así que esos quedan vacíos para que la IA o el usuario
    los completen.
    """
    api_key = (os.environ.get("PLANTNET_API_KEY") or "").strip()
    if not api_key:
        return None
    project = (os.environ.get("PLANTNET_PROJECT") or "all").strip()
    base = (os.environ.get("PLANTNET_API_URL") or "https://my-api.plantnet.org/v2/identify").strip().rstrip("/")
    timeout = float(os.environ.get("PLANTNET_TIMEOUT", "30"))
    media_type = _ALLOWED_MEDIA.get((content_type or "").lower().strip(), "image/jpeg")
    filename = "plant." + _EXT_BY_MEDIA.get(media_type, "jpg")
    try:
        resp = requests.post(
            f"{base}/{project}",
            params={"api-key": api_key, "include-related-images": "false", "lang": "es"},
            files={"images": (filename, image_bytes, media_type)},
            data={"organs": "auto"},
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError):
        return None

    results = data.get("results") or []
    if not results:
        return None
    top = results[0]
    try:
        score = float(top.get("score") or 0)
    except (TypeError, ValueError):
        score = 0.0
    species = top.get("species") or {}
    scientific = (species.get("scientificNameWithoutAuthor") or "").strip()
    commons = species.get("commonNames") or []
    common = (commons[0] if commons else "").strip()
    genus = ((species.get("genus") or {}).get("scientificNameWithoutAuthor") or "").strip()
    crop_name = common or genus or scientific
    if not crop_name:
        return None
    confidence = "alta" if score >= 0.5 else ("media" if score >= 0.2 else "baja")
    return {
        "crop_name": crop_name[:80],
        "species_name": scientific[:120],
        "variety_name": "",
        "category": "",
        "phenological_stage": "",
        "health_status": "",
        "confidence": confidence,
        "notes": f"Identificado con Pl@ntNet (precisión {round(score * 100)}%).",
    }


def identify_plant_from_image(image_bytes: bytes, content_type: str) -> dict:
    """Devuelve {ok, suggestions{...}, source, raw, error}.

    1) API pública (Pl@ntNet) si está configurada.
    2) Si falla o no hay clave, la IA (CLI de Claude).
    """
    pn = identify_plant_with_plantnet(image_bytes, content_type)
    if pn:
        return {"ok": True, "suggestions": pn, "source": "plantnet"}

    text = _cli_generate(_PROMPT, image_bytes=image_bytes, media_type=content_type)
    if text is None:
        return {"ok": False, "error": "vision_not_configured"}

    parsed = _extract_json(text)
    if not parsed:
        return {"ok": False, "error": "sin_json", "raw": text[:500]}

    suggestions = {
        "crop_name": (str(parsed.get("crop_name") or "")).strip()[:80],
        "species_name": (str(parsed.get("species_name") or "")).strip()[:120],
        "variety_name": (str(parsed.get("variety_name") or "")).strip()[:120],
        "category": _coerce_choice(parsed.get("category"), CATEGORY_VALUES),
        "phenological_stage": _coerce_choice(parsed.get("phenological_stage"), STAGE_VALUES),
        "health_status": _coerce_choice(parsed.get("health_status"), HEALTH_VALUES),
        "confidence": (str(parsed.get("confidence") or "")).strip().lower()[:10],
        "notes": (str(parsed.get("notes") or "")).strip()[:500],
    }
    return {"ok": True, "suggestions": suggestions, "source": "ia"}
