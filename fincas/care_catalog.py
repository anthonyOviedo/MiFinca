"""Catálogo de métricas de cuidado personalizadas con sus íconos PNG.

Cada entrada define el ícono predefinido (en fincas/images/care/<slug>.png),
el nombre legible y una frecuencia sugerida en días.
"""

CARE_METRIC_CATALOG = [
    {"slug": "deshierbe", "name": "Deshierbe", "default_freq": 21, "category": "Mantenimiento"},
    {"slug": "aporque", "name": "Aporque", "default_freq": 90, "category": "Mantenimiento"},
    {"slug": "tutorado", "name": "Tutorado", "default_freq": 60, "category": "Mantenimiento"},
    {"slug": "raleo-frutos", "name": "Raleo de frutos", "default_freq": 30, "category": "Mantenimiento"},
    {"slug": "mulching", "name": "Mulching", "default_freq": 60, "category": "Mantenimiento"},
    {"slug": "aireacion-suelo", "name": "Aireación de suelo", "default_freq": 90, "category": "Mantenimiento"},

    {"slug": "foliar", "name": "Foliar", "default_freq": 21, "category": "Nutrición"},
    {"slug": "encalado", "name": "Encalado", "default_freq": 180, "category": "Nutrición"},
    {"slug": "compostaje", "name": "Compostaje", "default_freq": 60, "category": "Nutrición"},
    {"slug": "ph-suelo", "name": "Medición de pH", "default_freq": 90, "category": "Nutrición"},
    {"slug": "analisis-suelo", "name": "Análisis de suelo", "default_freq": 365, "category": "Nutrición"},

    {"slug": "control-plagas", "name": "Control de plagas", "default_freq": 30, "category": "Sanidad"},
    {"slug": "control-fungicida", "name": "Fungicida", "default_freq": 21, "category": "Sanidad"},
    {"slug": "control-hierbas", "name": "Herbicida", "default_freq": 60, "category": "Sanidad"},
    {"slug": "inspeccion-sanitaria", "name": "Inspección sanitaria", "default_freq": 14, "category": "Sanidad"},
    {"slug": "trampa-amarilla", "name": "Trampa amarilla", "default_freq": 30, "category": "Sanidad"},

    {"slug": "polinizacion", "name": "Polinización manual", "default_freq": 7, "category": "Reproducción"},
    {"slug": "injerto", "name": "Injerto", "default_freq": 365, "category": "Reproducción"},
    {"slug": "trasplante", "name": "Trasplante", "default_freq": 365, "category": "Reproducción"},
    {"slug": "esqueje", "name": "Esqueje", "default_freq": 180, "category": "Reproducción"},
    {"slug": "floracion", "name": "Floración", "default_freq": 90, "category": "Reproducción"},
    {"slug": "fructificacion", "name": "Fructificación", "default_freq": 120, "category": "Reproducción"},

    {"slug": "sombra", "name": "Sombra / Tela", "default_freq": 30, "category": "Ambiente"},
    {"slug": "cortavientos", "name": "Cortavientos", "default_freq": 90, "category": "Ambiente"},
    {"slug": "temperatura-suelo", "name": "Temperatura suelo", "default_freq": 7, "category": "Ambiente"},
    {"slug": "humedad-sustrato", "name": "Humedad sustrato", "default_freq": 3, "category": "Ambiente"},

    {"slug": "recoleccion", "name": "Recolección", "default_freq": 7, "category": "Cosecha"},
    {"slug": "limpieza-cosecha", "name": "Limpieza post-cosecha", "default_freq": 30, "category": "Cosecha"},
    {"slug": "beneficio", "name": "Beneficio", "default_freq": 7, "category": "Cosecha"},

    {"slug": "riego-foliar", "name": "Riego foliar", "default_freq": 7, "category": "Otros"},
    {"slug": "limpieza-cuenca", "name": "Limpieza de cuenca", "default_freq": 30, "category": "Otros"},
    {"slug": "pintura-tronco", "name": "Pintura de tronco", "default_freq": 180, "category": "Otros"},
    {"slug": "refuerzo-tutor", "name": "Refuerzo de tutor", "default_freq": 60, "category": "Otros"},
]

CARE_METRIC_BY_SLUG = {m["slug"]: m for m in CARE_METRIC_CATALOG}


def icon_path_for_slug(slug: str) -> str:
    """Devuelve el path estático del ícono PNG de un slug del catálogo."""
    if slug in CARE_METRIC_BY_SLUG:
        return f"fincas/images/care/{slug}.png"
    return ""
