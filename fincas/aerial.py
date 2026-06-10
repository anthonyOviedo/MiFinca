"""Aerial map generation pipeline.

Takes a drone video uploaded by a user, extracts keyframes via ffmpeg
(provided by ``imageio-ffmpeg``), stitches them with OpenCV's
``cv2.Stitcher`` and stores the resulting mosaic on the related
``FarmAerialMap`` instance.

The pipeline is intentionally synchronous inside ``process_aerial_map`` and
is dispatched from the view in a background thread so the user gets an
immediate response and the UI can poll for progress.
"""

from __future__ import annotations

import json
import logging
import os
import resource
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import List

from django.conf import settings
from django.core.files import File
from django.db import close_old_connections

logger = logging.getLogger(__name__)

_STITCH_WORKER_ARG = "--aerial-stitch-worker"


def _rss_mb() -> int:
    """Resident-set size of the current process in MB (Linux)."""
    try:
        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
    except Exception:
        return -1


# ---------------------------------------------------------------------------
# ffmpeg helpers
# ---------------------------------------------------------------------------


def _ffmpeg_executable() -> str:
    """Return a usable ffmpeg binary path.

    Prefer ``imageio_ffmpeg`` (ships a static binary, no system install
    required). Fall back to ``ffmpeg`` on PATH if the package is missing.
    """

    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # pragma: no cover - defensive
        return "ffmpeg"


def extract_frames(
    video_path: Path,
    out_dir: Path,
    fps: float = 1.0,
    max_frames: int = 60,
    max_width: int = 1280,
) -> List[Path]:
    """Extract downsampled keyframes from ``video_path`` into ``out_dir``."""

    out_dir.mkdir(parents=True, exist_ok=True)
    pattern = out_dir / "frame_%04d.jpg"
    cmd = [
        _ffmpeg_executable(),
        "-y",
        "-i",
        str(video_path),
        "-vf",
        f"fps={fps},scale='min({max_width},iw)':-2",
        "-frames:v",
        str(max_frames),
        "-q:v",
        "3",
        str(pattern),
    ]
    logger.info(
        "aerial: extract_frames input=%s size=%s rss_mb=%s",
        video_path,
        video_path.stat().st_size if video_path.exists() else "?",
        _rss_mb(),
    )
    logger.info("aerial: running ffmpeg cmd=%s", " ".join(cmd))
    t0 = time.perf_counter()
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=False,
    )
    elapsed = time.perf_counter() - t0
    if result.returncode != 0:
        raise RuntimeError(
            f"ffmpeg falló (rc={result.returncode}): {result.stderr[-500:]}"
        )
    frames = sorted(out_dir.glob("frame_*.jpg"))
    if not frames:
        raise RuntimeError("ffmpeg no produjo frames; ¿el video está vacío?")
    sizes = [p.stat().st_size for p in frames]
    logger.info(
        "aerial: extract_frames produced=%d in %.2fs total_bytes=%d rss_mb=%s",
        len(frames),
        elapsed,
        sum(sizes),
        _rss_mb(),
    )
    return frames


def normalize_video_for_processing(
    video_path: Path,
    out_path: Path,
    *,
    max_width: int = 1280,
    crf: int = 28,
) -> Path:
    """Normalize the uploaded video into a lighter MP4 before stitching.

    This step does not change the original upload stored in Django. It creates
    a temporary processing copy with a more predictable codec/size profile so
    ffmpeg frame extraction and OpenCV stitching are cheaper and more stable.
    """

    out_path.parent.mkdir(parents=True, exist_ok=True)
    base_cmd = [
        _ffmpeg_executable(),
        "-y",
        "-i",
        str(video_path),
        "-an",
        "-vf",
        f"scale='min({max_width},iw)':-2",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
    ]

    attempts = [
        [
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            str(crf),
        ],
        [
            "-c:v",
            "mpeg4",
            "-q:v",
            "6",
        ],
    ]

    errors: list[str] = []
    for codec_args in attempts:
        cmd = [*base_cmd, *codec_args, str(out_path)]
        logger.info("aerial: normalizing video cmd=%s", " ".join(cmd))
        t0 = time.perf_counter()
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
        )
        elapsed = time.perf_counter() - t0
        if result.returncode == 0 and out_path.exists() and out_path.stat().st_size > 0:
            logger.info(
                "aerial: normalized video %s -> %s bytes in %.2fs codec=%s",
                video_path.stat().st_size,
                out_path.stat().st_size,
                elapsed,
                codec_args[1] if len(codec_args) > 1 else "?",
            )
            return out_path
        errors.append(
            f"rc={result.returncode} elapsed={elapsed:.1f}s "
            + (result.stderr[-300:] if result.stderr else "")
        )

    raise RuntimeError(
        "ffmpeg no pudo normalizar el video para procesamiento: "
        + " | ".join(errors)
    )


# ---------------------------------------------------------------------------
# OpenCV stitching
# ---------------------------------------------------------------------------


def _copy_fallback_frame(frame_paths: List[Path], out_image: Path, reason: str) -> dict:
    """Write a safe single-frame fallback without invoking OpenCV."""

    readable_frames = [
        path for path in frame_paths if path.exists() and path.stat().st_size > 0
    ]
    if not readable_frames:
        raise RuntimeError("No hay frames disponibles para generar el fallback.")

    # JPEG file size is a cheap proxy for detail when OpenCV is unavailable or stuck.
    best_frame = max(readable_frames, key=lambda path: path.stat().st_size)
    out_image.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(best_frame, out_image)
    return {
        "mode": f"single_frame_{reason}",
        "frame_count": len(readable_frames),
        "fallback_frame": best_frame.name,
    }


def _stitch_frames_direct(frame_paths: List[Path], out_image: Path) -> dict:
    """Stitch ``frame_paths`` into a single mosaic written to ``out_image``.

    Returns a dict with ``mode`` (``"panorama"`` or ``"single_frame"``) and
    ``frame_count`` describing how the result was produced.
    """

    import cv2  # imported lazily to keep Django startup fast
    import numpy as np  # noqa: F401  (cv2 needs numpy in env)

    logger.info(
        "aerial: stitch start cv2=%s frames=%d rss_mb=%s",
        cv2.__version__,
        len(frame_paths),
        _rss_mb(),
    )

    images = []
    for path in frame_paths:
        img = cv2.imread(str(path))
        if img is None:
            logger.warning("aerial: stitch could not read frame=%s", path)
            continue
        images.append(img)

    if not images:
        raise RuntimeError("No se pudo leer ningún frame extraído.")

    sample = images[0]
    logger.info(
        "aerial: stitch loaded=%d shape=%s dtype=%s rss_mb=%s",
        len(images),
        sample.shape,
        sample.dtype,
        _rss_mb(),
    )

    status_names = {
        getattr(cv2, "Stitcher_OK", 0): "OK",
        getattr(cv2, "Stitcher_ERR_NEED_MORE_IMGS", 1): "ERR_NEED_MORE_IMGS",
        getattr(cv2, "Stitcher_ERR_HOMOGRAPHY_EST_FAIL", 2): "ERR_HOMOGRAPHY_EST_FAIL",
        getattr(cv2, "Stitcher_ERR_CAMERA_PARAMS_ADJUST_FAIL", 3): "ERR_CAMERA_PARAMS_ADJUST_FAIL",
    }

    def _make_stitcher(mode):
        try:
            return cv2.Stitcher_create(mode)
        except AttributeError:  # OpenCV < 4
            return cv2.Stitcher.create(mode)

    # Drone nadir footage is a planar scan, not a rotational panorama,
    # so SCANS (affine) usually succeeds where PANORAMA fails. We still
    # try PANORAMA as a second attempt before falling back to best frame.
    attempts = [
        ("scans", cv2.Stitcher_SCANS),
        ("panorama", cv2.Stitcher_PANORAMA),
    ]
    last_status = None
    for label, mode in attempts:
        logger.info("aerial: stitch attempt mode=%s rss_mb=%s", label, _rss_mb())
        t0 = time.perf_counter()
        stitcher = _make_stitcher(mode)
        status, pano = stitcher.stitch(images)
        elapsed = time.perf_counter() - t0
        last_status = status
        if status == cv2.Stitcher_OK and pano is not None:
            cv2.imwrite(str(out_image), pano)
            logger.info(
                "aerial: stitch ok mode=%s frames=%d elapsed=%.2fs pano_shape=%s rss_mb=%s",
                label,
                len(images),
                elapsed,
                pano.shape,
                _rss_mb(),
            )
            return {"mode": label, "frame_count": len(images)}
        logger.warning(
            "aerial: stitcher mode=%s status=%s (%s) frames=%d elapsed=%.2fs",
            label,
            status,
            status_names.get(status, "UNKNOWN"),
            len(images),
            elapsed,
        )

    logger.warning(
        "aerial: ningún modo de stitcher tuvo éxito (último status=%s %s) "
        "-- usando mejor frame como fallback",
        last_status,
        status_names.get(last_status, "UNKNOWN"),
    )
    return _copy_fallback_frame(frame_paths, out_image, "stitch_failed")


def _stitch_worker_main(argv: list[str]) -> int:
    if len(argv) < 4:
        print(
            "usage: aerial.py --aerial-stitch-worker OUT_IMAGE RESULT_JSON FRAME...",
            file=sys.stderr,
        )
        return 2

    out_image = Path(argv[1])
    result_path = Path(argv[2])
    frame_paths = [Path(value) for value in argv[3:]]
    try:
        info = _stitch_frames_direct(frame_paths, out_image)
        result_path.write_text(
            json.dumps({"ok": True, "info": info}, ensure_ascii=False),
            encoding="utf-8",
        )
        return 0
    except Exception as exc:  # noqa: BLE001 - worker reports failures as JSON
        logger.exception("aerial: stitch worker failed")
        result_path.write_text(
            json.dumps({"ok": False, "error": str(exc)[:1000]}, ensure_ascii=False),
            encoding="utf-8",
        )
        return 1


def _run_stitch_worker(
    frame_paths: List[Path],
    out_image: Path,
    *,
    timeout_seconds: int,
) -> dict:
    result_path = out_image.with_suffix(f"{out_image.suffix}.stitch.json")
    result_path.unlink(missing_ok=True)
    cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        _STITCH_WORKER_ARG,
        str(out_image),
        str(result_path),
        *(str(path) for path in frame_paths),
    ]
    env = os.environ.copy()
    env.setdefault("PYTHONUNBUFFERED", "1")
    logger.info(
        "aerial: stitch worker spawn frames=%d timeout=%ss out=%s",
        len(frame_paths),
        timeout_seconds,
        out_image,
    )
    t0 = time.perf_counter()
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        elapsed = time.perf_counter() - t0
        logger.warning(
            "aerial: stitch worker TIMEOUT after %.1fs (limit=%ss) frames=%d",
            elapsed,
            timeout_seconds,
            len(frame_paths),
        )
        raise TimeoutError(
            f"OpenCV tardó más de {timeout_seconds} segundos construyendo el mosaico."
        ) from exc
    elapsed = time.perf_counter() - t0
    logger.info(
        "aerial: stitch worker done rc=%s elapsed=%.2fs stdout_tail=%r stderr_tail=%r",
        result.returncode,
        elapsed,
        (result.stdout or "")[-200:],
        (result.stderr or "")[-200:],
    )

    if not result_path.exists():
        stderr_tail = (result.stderr or "")[-500:]
        raise RuntimeError(
            "El worker de mosaico no produjo resultado "
            f"(rc={result.returncode}): {stderr_tail}"
        )

    try:
        payload = json.loads(result_path.read_text(encoding="utf-8"))
    finally:
        result_path.unlink(missing_ok=True)

    if not payload.get("ok"):
        raise RuntimeError(payload.get("error") or "El worker de mosaico falló.")
    return payload["info"]


def stitch_frames(frame_paths: List[Path], out_image: Path) -> dict:
    """Stitch frames with a hard timeout and safe fallback.

    ``cv2.Stitcher.stitch`` can hang inside native OpenCV code for some drone
    clips. Running it in a child process lets us kill only the risky work while
    keeping Django alive and still returning a usable overlay image.
    """

    timeout_seconds = int(os.environ.get("AERIAL_STITCH_TIMEOUT_SECONDS", "120"))
    if settings.configured:
        timeout_seconds = int(getattr(settings, "AERIAL_STITCH_TIMEOUT_SECONDS", 120))
    if timeout_seconds <= 0:
        return _stitch_frames_direct(frame_paths, out_image)

    try:
        return _run_stitch_worker(
            frame_paths,
            out_image,
            timeout_seconds=timeout_seconds,
        )
    except TimeoutError as exc:
        logger.warning("aerial: stitch timed out; using fallback frame: %s", exc)
        return _copy_fallback_frame(frame_paths, out_image, "timeout")
    except Exception as exc:  # noqa: BLE001 - keep processing resilient
        logger.warning("aerial: stitch worker failed; using fallback frame: %s", exc)
        return _copy_fallback_frame(frame_paths, out_image, "error")


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------


def process_aerial_map(aerial_map_id: int) -> None:
    """Run the full pipeline for a given ``FarmAerialMap`` row."""

    # Local import avoids circular import at module load time.
    from .models import FarmAerialMap

    close_old_connections()
    try:
        aerial = FarmAerialMap.objects.get(pk=aerial_map_id)
    except FarmAerialMap.DoesNotExist:
        logger.warning("aerial: map %s no existe", aerial_map_id)
        return

    aerial.set_processing_state(
        status=FarmAerialMap.Status.PROCESSING,
        progress=8,
        stage="Preparando archivos",
        message="Proceso iniciado en el servidor.",
        clear_error=True,
    )
    logger.info(
        "aerial: process_aerial_map start map_id=%s farm_id=%s video=%s rss_mb=%s",
        aerial_map_id,
        aerial.farm_id,
        getattr(aerial.video, "name", "?"),
        _rss_mb(),
    )
    pipeline_t0 = time.perf_counter()

    workdir = Path(tempfile.mkdtemp(prefix=f"aerial_{aerial_map_id}_"))
    try:
        video_path = Path(aerial.video.path)
        processing_video_path = video_path
        normalized_video_path = workdir / "normalized.mp4"
        try:
            aerial.set_processing_state(
                progress=18,
                stage="Normalizando video",
                message="Normalizando el video para acelerar el análisis.",
            )
            processing_video_path = normalize_video_for_processing(
                video_path,
                normalized_video_path,
                max_width=getattr(
                    settings, "AERIAL_SERVER_COMPRESS_MAX_WIDTH", 1280
                ),
                crf=getattr(settings, "AERIAL_SERVER_COMPRESS_CRF", 28),
            )
            aerial.set_processing_state(
                progress=32,
                stage="Extrayendo frames",
                message="Video normalizado. Iniciando extracción de frames.",
            )
        except Exception as exc:  # noqa: BLE001 - best effort fallback
            logger.warning(
                "aerial: no se pudo normalizar el video %s, sigo con el original: %s",
                aerial_map_id,
                exc,
            )
            aerial.set_processing_state(
                progress=28,
                stage="Extrayendo frames",
                message="No se pudo normalizar el video; sigo con el archivo original.",
            )
        frames_dir = workdir / "frames"
        frames = extract_frames(processing_video_path, frames_dir)
        aerial.set_processing_state(
            progress=58,
            stage="Analizando frames",
            message=f"Se extrajeron {len(frames)} frames útiles del video.",
        )
        mosaic_path = workdir / "mosaic.jpg"
        aerial.set_processing_state(
            progress=74,
            stage="Construyendo mosaico",
            message="Uniendo frames para construir el mapa aéreo.",
        )
        info = stitch_frames(frames, mosaic_path)
        aerial.set_processing_state(
            progress=92,
            stage="Guardando resultado",
            message=(
                f"Mosaico generado en modo {info['mode']} con "
                f"{info['frame_count']} frames."
            ),
        )

        with mosaic_path.open("rb") as fh:
            aerial.image.save(
                f"farm_{aerial.farm_id}_aerial_{aerial_map_id}.jpg",
                File(fh),
                save=False,
            )
        aerial.frame_count = info["frame_count"]
        aerial.status = FarmAerialMap.Status.READY
        aerial.error = ""
        aerial.processing_progress = 100
        aerial.processing_stage = "Mapa listo"
        aerial.append_processing_log(
            "El mapa aéreo quedó listo para posicionarlo sobre la finca."
        )
        aerial.save()
        logger.info(
            "aerial: map %s listo (modo=%s frames=%s) total=%.2fs rss_mb=%s",
            aerial_map_id,
            info["mode"],
            info["frame_count"],
            time.perf_counter() - pipeline_t0,
            _rss_mb(),
        )
    except Exception as exc:  # noqa: BLE001 - we want to surface anything
        logger.exception("aerial: fallo procesando map %s", aerial_map_id)
        aerial.set_processing_state(
            status=FarmAerialMap.Status.FAILED,
            progress=max(min(aerial.processing_progress, 99), 1),
            stage="Procesamiento fallido",
            message=f"El procesamiento falló: {str(exc)[:220]}",
            error=str(exc)[:1000],
        )
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
        close_old_connections()


def dispatch_aerial_processing(aerial_map_id: int) -> None:
    """Run ``process_aerial_map`` in a daemon thread (no Celery dependency)."""

    thread = threading.Thread(
        target=process_aerial_map,
        args=(aerial_map_id,),
        name=f"aerial-{aerial_map_id}",
        daemon=True,
    )
    thread.start()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == _STITCH_WORKER_ARG:
        raise SystemExit(_stitch_worker_main(sys.argv[1:]))
    raise SystemExit("Este módulo solo se ejecuta como worker interno de mosaico.")
