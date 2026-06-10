"""Cuidados de plantas: cálculo de fase lunar y umbral de lluvia.

Sin dependencias externas: usa la longitud sinódica conocida (29.530588853 días)
y una luna nueva de referencia (2000-01-06 18:14 UTC) para estimar la fase.
La precisión es ±1 día, suficiente para decidir si toca podar en menguante.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

RAIN_RESET_MM_THRESHOLD = 10.0
SYNODIC_MONTH_DAYS = 29.530588853
_REFERENCE_NEW_MOON = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)


def _moon_age_days(reference: date | None = None) -> float:
    if reference is None:
        reference = date.today()
    when = datetime(reference.year, reference.month, reference.day, 12, 0, tzinfo=timezone.utc)
    delta = (when - _REFERENCE_NEW_MOON).total_seconds() / 86400.0
    return delta % SYNODIC_MONTH_DAYS


def current_moon_phase(reference: date | None = None) -> tuple[str, float]:
    """Retorna (fase, edad_lunar_dias).

    Fases:
      nueva       — primeros ~1.85 días
      creciente   — entre nueva y llena (waxing)
      llena       — pico de iluminación (~3.7 días alrededor del día 14.77)
      menguante   — entre llena y nueva (waning) — IDEAL PARA PODA
    """
    age = _moon_age_days(reference)
    half = SYNODIC_MONTH_DAYS / 2.0
    window = 1.84566  # ±1.85 días alrededor de nueva/llena
    if age < window or age > SYNODIC_MONTH_DAYS - window:
        return "nueva", age
    if abs(age - half) < window:
        return "llena", age
    if age < half:
        return "creciente", age
    return "menguante", age


def moon_pruning_quality_pct(reference: date | None = None) -> int:
    """Calidad lunar para podar, 0-100.

    100 = mitad de menguante (ideal para podar).
    0 = mitad de creciente (peor momento).
    Nueva y llena ~50 (transición).
    """
    age = _moon_age_days(reference)
    ideal_age = SYNODIC_MONTH_DAYS * 0.75  # mitad de menguante (~22.15)
    diff = abs(age - ideal_age)
    if diff > SYNODIC_MONTH_DAYS / 2.0:
        diff = SYNODIC_MONTH_DAYS - diff
    max_diff = SYNODIC_MONTH_DAYS / 2.0
    pct = (1.0 - diff / max_diff) * 100.0
    return max(0, min(100, int(round(pct))))


def days_until_next_waning(reference: date | None = None) -> int:
    """Cuántos días faltan para que entre luna menguante (post-llena)."""
    age = _moon_age_days(reference)
    half = SYNODIC_MONTH_DAYS / 2.0
    target = half + 1.84566  # fin de la ventana de llena = inicio menguante
    if age >= target and age < SYNODIC_MONTH_DAYS - 1.84566:
        return 0
    if age < target:
        return int(round(target - age))
    return int(round(SYNODIC_MONTH_DAYS - age + target))
