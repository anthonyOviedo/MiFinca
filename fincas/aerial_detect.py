"""Detección de cultivos desde el ortomosaico (vista cenital).

Enfoque híbrido:
  * OpenCV segmenta la vegetación y estima centroides de matas, espaciado y filas.
  * Claude (vía el proxy de plant_vision) valida/nombra el patrón y corrige el conteo.

Fase 3 (bajo copa): detecta copas de árboles de sombra y proyecta una rejilla
regular (extrapolación geométrica) para estimar matas tapadas. Los puntos
estimados se marcan aparte y el usuario los confirma/borra.

El mapeo píxel→geo usa las anclas del ortomosaico (3 esquinas lat/lng), el mismo
modelo afín que el overlay de Leaflet en farm_detail_map.js.
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

from django.db import close_old_connections

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Mapeo píxel -> geo
# ---------------------------------------------------------------------------

def pixel_to_latlng_fn(anchors, img_w, img_h):
    """anchors = [topLeft, topRight, bottomLeft] en (lat, lng).
    Devuelve f(px, py) -> (lat, lng) por interpolación afín en el plano imagen."""
    tl, tr, bl = anchors
    w = max(1.0, float(img_w))
    h = max(1.0, float(img_h))

    def f(px, py):
        u = px / w
        v = py / h
        lat = tl[0] + u * (tr[0] - tl[0]) + v * (bl[0] - tl[0])
        lng = tl[1] + u * (tr[1] - tl[1]) + v * (bl[1] - tl[1])
        return (lat, lng)

    return f


def bounds_to_latlng_fn(bounds, img_w, img_h):
    """Fallback axis-aligned cuando no hay anclas: bounds = 2 esquinas [lat,lng].
    Asume norte arriba (py=0 => lat máxima)."""
    lats = [bounds[0][0], bounds[1][0]]
    lngs = [bounds[0][1], bounds[1][1]]
    min_lat, max_lat = min(lats), max(lats)
    min_lng, max_lng = min(lngs), max(lngs)
    w = max(1.0, float(img_w))
    h = max(1.0, float(img_h))

    def f(px, py):
        u = px / w
        v = py / h
        lng = min_lng + u * (max_lng - min_lng)
        lat = max_lat - v * (max_lat - min_lat)
        return (lat, lng)

    return f


def make_projector(aerial_serialized, img_w, img_h):
    """Construye el proyector píxel->geo a partir del dict serializado del aéreo."""
    anchors = aerial_serialized.get("anchors")
    if anchors and len(anchors) == 3:
        return pixel_to_latlng_fn(anchors, img_w, img_h)
    bounds = aerial_serialized.get("bounds")
    if bounds and len(bounds) == 2:
        return bounds_to_latlng_fn(bounds, img_w, img_h)
    return None


# ---------------------------------------------------------------------------
# Paso CV: segmentación de vegetación y centroides de matas
# ---------------------------------------------------------------------------

def detect_plants_cv(image_path: str) -> dict:
    """Detecta centroides de matas y métricas básicas sobre el ortomosaico.

    Devuelve {centroids_px, spacing_px, rows, count, bbox_px, img_w, img_h,
              green_mask_path?}. Determinístico, sin costo de IA.
    """
    import cv2
    import numpy as np

    img = cv2.imread(str(image_path))
    if img is None:
        raise RuntimeError("No se pudo leer el ortomosaico para detección.")

    h, w = img.shape[:2]
    # Reescalar para acotar costo si la imagen es enorme.
    max_side = 2000
    scale = 1.0
    if max(h, w) > max_side:
        scale = max_side / float(max(h, w))
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        h, w = img.shape[:2]

    b, g, r = cv2.split(img.astype(np.float32))
    # Excess Green (ExG) = 2G - R - B: resalta vegetación.
    exg = 2 * g - r - b
    exg = cv2.normalize(exg, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    _, mask = cv2.threshold(exg, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=1)

    num, labels, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)

    areas = stats[1:, cv2.CC_STAT_AREA] if num > 1 else np.array([])
    plant_centroids = []
    canopy_boxes = []
    if areas.size:
        median_area = float(np.median(areas))
        # Umbral de mata: descarta ruido (muy pequeño) y copas gigantes (muy grande).
        min_area = max(6.0, median_area * 0.25)
        big_area = max(median_area * 12.0, (w * h) * 0.01)
        for i in range(1, num):
            area = float(stats[i, cv2.CC_STAT_AREA])
            cx, cy = centroids[i]
            if area >= big_area:
                # Posible copa de árbol de sombra (Fase 3).
                x = int(stats[i, cv2.CC_STAT_LEFT])
                y = int(stats[i, cv2.CC_STAT_TOP])
                bw = int(stats[i, cv2.CC_STAT_WIDTH])
                bh = int(stats[i, cv2.CC_STAT_HEIGHT])
                canopy_boxes.append([x, y, bw, bh])
                continue
            if area < min_area:
                continue
            plant_centroids.append([float(cx), float(cy)])

    spacing_px = _estimate_spacing(plant_centroids)
    bbox_px = _bbox_of(plant_centroids)

    return {
        "centroids_px": plant_centroids,
        "spacing_px": spacing_px,
        "rows": _estimate_rows(plant_centroids, spacing_px),
        "count": len(plant_centroids),
        "bbox_px": bbox_px,
        "canopy_boxes_px": canopy_boxes,
        "img_w": w,
        "img_h": h,
        "scale": scale,
    }


def _estimate_spacing(centroids) -> float:
    import numpy as np

    if len(centroids) < 2:
        return 0.0
    pts = np.array(centroids)
    # Distancia al vecino más cercano (muestra acotada para costo).
    sample = pts if len(pts) <= 400 else pts[np.random.choice(len(pts), 400, replace=False)]
    dists = []
    for p in sample:
        d = np.sqrt(((pts - p) ** 2).sum(axis=1))
        d = d[d > 0]
        if d.size:
            dists.append(d.min())
    return float(np.median(dists)) if dists else 0.0


def _estimate_rows(centroids, spacing_px) -> int:
    import numpy as np

    if len(centroids) < 2 or spacing_px <= 0:
        return 0
    ys = np.array([c[1] for c in centroids])
    span = ys.max() - ys.min()
    return max(1, int(round(span / max(spacing_px, 1e-6))) + 1)


def _bbox_of(centroids):
    if not centroids:
        return None
    xs = [c[0] for c in centroids]
    ys = [c[1] for c in centroids]
    return [min(xs), min(ys), max(xs), max(ys)]


# ---------------------------------------------------------------------------
# Paso Claude: validación / nombrado del patrón
# ---------------------------------------------------------------------------

_AERIAL_PROMPT = """Eres un agrónomo experto analizando una FOTO AÉREA (vista cenital/desde arriba) de un lote en una finca de Costa Rica.

Un análisis automático por visión detectó aproximadamente {count} plantas en unas {rows} filas, con espaciado estimado de {spacing_px} px entre matas.

Devuelve SOLO un objeto JSON válido (sin markdown) con estas claves:
{{
  "crop_name": "nombre común del cultivo (ej. Café, Banano, Cítricos)",
  "category": "uno de: planta, arbol, cultivo",
  "rows": entero (corrige el número de filas si el conteo CV parece errado),
  "spacing_m": número (espaciado estimado entre matas en metros, ej. 1.5),
  "count": entero (corrige el conteo si el CV se equivocó claramente),
  "pattern": "descripción breve del patrón (ej. 'café en contorno bajo sombra')",
  "confidence": "alta | media | baja",
  "notes": "observaciones visibles (sombra, vigor, calles)"
}}
Reglas: si no puedes determinar algo, deja cadena vacía o repite el valor del CV. Responde solo el JSON."""


def claude_validate(image_bytes: bytes, media_type: str, cv_summary: dict) -> dict:
    """Pide a Claude que valide/nombre el patrón. Devuelve {} si no está disponible."""
    from .plant_vision import _cli_generate, _extract_json, vision_enabled

    if not vision_enabled():
        return {}
    prompt = _AERIAL_PROMPT.format(
        count=cv_summary.get("count", 0),
        rows=cv_summary.get("rows", 0),
        spacing_px=round(cv_summary.get("spacing_px", 0) or 0, 1),
    )
    try:
        text = _cli_generate(prompt, image_bytes=image_bytes, media_type=media_type)
    except Exception:  # noqa: BLE001
        return {}
    if not text:
        return {}
    data = _extract_json(text) or {}
    return data


# ---------------------------------------------------------------------------
# Fase 3: copas de sombra y extrapolación geométrica de la rejilla
# ---------------------------------------------------------------------------

def fit_grid(centroids_px, spacing_px):
    """Ajusta orientación dominante y pasos de la rejilla a partir de los centroides.
    Devuelve {origin, ux, uy} en píxeles (vectores de paso entre matas)."""
    import numpy as np

    if len(centroids_px) < 3 or spacing_px <= 0:
        return None
    pts = np.array(centroids_px, dtype=float)
    centered = pts - pts.mean(axis=0)
    # PCA: eje principal = dirección de las filas.
    _, _, vh = np.linalg.svd(centered, full_matrices=False)
    ux = vh[0] * spacing_px           # paso a lo largo de la fila
    uy = vh[1] * spacing_px           # paso entre filas (calle)
    origin = pts[np.argmin(pts.sum(axis=1))]  # esquina superior-izquierda aprox
    return {"origin": origin.tolist(), "ux": ux.tolist(), "uy": uy.tolist()}


def extrapolate_under_canopy(grid, canopy_boxes_px, visible_centroids, spacing_px, img_w, img_h):
    """Proyecta nodos de la rejilla dentro de las cajas de copa que no coincidan
    con una mata visible. Devuelve lista de centroides estimados en píxeles."""
    import numpy as np

    if not grid or not canopy_boxes_px or spacing_px <= 0:
        return []
    origin = np.array(grid["origin"], dtype=float)
    ux = np.array(grid["ux"], dtype=float)
    uy = np.array(grid["uy"], dtype=float)
    if np.linalg.norm(ux) < 1e-6 or np.linalg.norm(uy) < 1e-6:
        return []

    visible = np.array(visible_centroids, dtype=float) if visible_centroids else np.empty((0, 2))
    min_sep = spacing_px * 0.5

    def near_visible(pt):
        if visible.shape[0] == 0:
            return False
        d = np.sqrt(((visible - pt) ** 2).sum(axis=1))
        return bool(d.min() < min_sep)

    estimated = []
    # Rango de índices de rejilla acotado por el tamaño de la imagen.
    n = int(max(img_w, img_h) / max(spacing_px, 1e-6)) + 2
    for box in canopy_boxes_px:
        x, y, bw, bh = box
        for i in range(-n, n):
            for j in range(-n, n):
                pt = origin + i * ux + j * uy
                px, py = pt[0], pt[1]
                if not (x <= px <= x + bw and y <= py <= y + bh):
                    continue
                if near_visible(pt):
                    continue
                # Evitar duplicar estimados muy cercanos.
                if estimated:
                    ed = np.sqrt(((np.array(estimated) - pt) ** 2).sum(axis=1))
                    if ed.min() < min_sep:
                        continue
                estimated.append([float(px), float(py)])
    # Cota de seguridad para no generar miles de puntos.
    return estimated[:2000]


# ---------------------------------------------------------------------------
# Orquestación
# ---------------------------------------------------------------------------

def run_detection(image_path: str, aerial_serialized: dict, *, with_canopy: bool = True) -> dict:
    """Corre CV + Claude (+ extrapolación bajo copa) y devuelve el resultado en geo."""
    cv = detect_plants_cv(image_path)
    projector = make_projector(aerial_serialized, cv["img_w"], cv["img_h"])

    ai = {}
    try:
        crop_bytes, media_type = _read_image_bytes(image_path)
        if crop_bytes:
            ai = claude_validate(crop_bytes, media_type, cv)
    except Exception:  # noqa: BLE001
        ai = {}

    def to_geo(points_px):
        if not projector:
            return []
        out = []
        for px, py in points_px:
            lat, lng = projector(px, py)
            out.append({"lat": round(lat, 6), "lon": round(lng, 6)})
        return out

    detected_points = to_geo(cv["centroids_px"])

    predicted_points = []
    canopy_polygons = []
    if with_canopy and cv.get("canopy_boxes_px"):
        grid = fit_grid(cv["centroids_px"], cv["spacing_px"])
        est_px = extrapolate_under_canopy(
            grid,
            cv["canopy_boxes_px"],
            cv["centroids_px"],
            cv["spacing_px"],
            cv["img_w"],
            cv["img_h"],
        )
        predicted_points = to_geo(est_px)
        # Polígonos de copa (para mostrar de dónde salió la estimación).
        for x, y, bw, bh in cv["canopy_boxes_px"]:
            if not projector:
                break
            corners = [(x, y), (x + bw, y), (x + bw, y + bh), (x, y + bh)]
            ring = [list(projector(cx, cy)) for cx, cy in corners]
            canopy_polygons.append(ring)

    source = "aerial_ai" if ai else "aerial_cv"
    return {
        "source": source,
        "detected_points": detected_points,
        "predicted_points": predicted_points,
        "canopy_polygons": canopy_polygons,
        "cv": {
            "count": cv["count"],
            "rows": cv["rows"],
            "spacing_px": cv["spacing_px"],
            "img_w": cv["img_w"],
            "img_h": cv["img_h"],
        },
        "ai": ai,
        "has_projection": bool(projector),
    }


def _read_image_bytes(image_path: str):
    path = Path(image_path)
    if not path.exists():
        return None, None
    suffix = path.suffix.lower()
    media = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }.get(suffix, "image/jpeg")
    return path.read_bytes(), media


# ---------------------------------------------------------------------------
# Worker en segundo plano
# ---------------------------------------------------------------------------

def process_detection_run(run_id: int) -> None:
    from .models import CropDetectionRun, FarmAerialMap

    close_old_connections()
    run = CropDetectionRun.objects.filter(pk=run_id).select_related("aerial_map").first()
    if run is None:
        return
    run.status = CropDetectionRun.Status.PROCESSING
    run.save(update_fields=["status", "updated_at"])
    try:
        aerial = run.aerial_map
        if aerial is None or not aerial.image:
            raise RuntimeError("No hay ortomosaico para analizar.")
        # Serializa la colocación (anclas/bounds) sin depender de views.
        from .views import _serialize_aerial

        serialized = _serialize_aerial(aerial)
        image_path = aerial.image.path
        result = run_detection(image_path, serialized, with_canopy=True)
        run.result_json = result
        run.status = CropDetectionRun.Status.READY
        run.error = ""
        run.save(update_fields=["result_json", "status", "error", "updated_at"])
    except Exception as exc:  # noqa: BLE001
        logger.exception("detection run %s failed", run_id)
        run.status = CropDetectionRun.Status.FAILED
        run.error = str(exc)[:1000]
        run.save(update_fields=["status", "error", "updated_at"])
    finally:
        close_old_connections()


def dispatch_detection(run_id: int) -> None:
    """Corre process_detection_run en un hilo daemon (sin dependencia de Celery)."""
    thread = threading.Thread(
        target=process_detection_run,
        args=(run_id,),
        name=f"detect-{run_id}",
        daemon=True,
    )
    thread.start()
