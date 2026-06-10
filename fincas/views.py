import base64
import binascii
import json
import math
import re
import shutil
import uuid
from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode

from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import RequestDataTooBig
from django.core.files import File
from django.core.files.base import ContentFile
from django.db.models import Count, Max, Prefetch, Q, Sum
from django.http import FileResponse, Http404, HttpResponseForbidden, JsonResponse
from django.conf import settings
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from .access import (
    filter_farms_for_user,
    filter_reports_for_user,
    filter_tasks_for_user,
    get_user_organizations,
)
from .agronomy import apply_agronomy_recommendation, build_agronomy_recommendation
from .forms import (
    AgronomyChatForm,
    AgronomyDocumentUploadForm,
    FarmForm,
    CropRecordForm,
    HarvestReceiverInvoiceForm,
    HarvestRegisterForm,
    OrganizationForm,
    TaskForm,
    TaskQuickCreateForm,
    TaskStatusForm,
    UserCreateForm,
    UserEditForm,
    UserSettingsForm,
)
from .models import (
    AgronomyDocument,
    AgronomyRecommendation,
    CareEvent,
    Farm,
    FarmAerialMap,
    FarmClimateMonthly,
    FarmQuickRegisterToken,
    FarmScan3D,
    FarmWeatherForecast,
    CropImage,
    CropDetectionRun,
    CropPoint,
    CropRecord,
    PlantCareMetric,
    PlantScan,
    DEFAULT_AGRONOMY_LIBRARY_NAME,
    DEFAULT_AGRONOMY_LIBRARY_PRESETS,
    HarvestAllocation,
    HarvestReceiverInvoice,
    HarvestReport,
    Organization,
    QuickRegistration,
    Role,
    Task,
    TaskComment,
    TaskStatus,
)
from .aerial import dispatch_aerial_processing
from .agronomy_host_agent import call_host_agronomy_agent
from .roles import can_manage as _can_manage, can_move_tasks as _can_move_tasks, get_user_role
from .services import update_farm_geodata

# Tamaño de lote para la carga incremental del inventario de plantas.
FARM_PLANTS_PAGE = 6


def _save_crop_images(record: CropRecord, files) -> None:
    for uploaded in files:
        CropImage.objects.create(record=record, image=uploaded)


def _camera_image_fallback_files(post_data) -> list[ContentFile]:
    data_url = (post_data.get("camera_image_data") or "").strip()
    if not data_url.startswith("data:image/") or ";base64," not in data_url:
        return []
    header, encoded = data_url.split(",", 1)
    content_type = header[5:].split(";", 1)[0].lower()
    if not content_type.startswith("image/"):
        return []
    extensions = {
        "image/jpeg": "jpg",
        "image/jpg": "jpg",
        "image/png": "png",
        "image/webp": "webp",
        "image/heic": "heic",
        "image/heif": "heif",
    }
    ext = extensions.get(content_type, content_type.split("/", 1)[-1] or "jpg")
    name = Path(post_data.get("camera_image_name") or "").name
    if not name or "." not in name:
        name = f"foto-camara-{uuid.uuid4().hex}.{ext}"
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        return []
    if not raw:
        return []
    return [ContentFile(raw, name=name)]


def _safe_next_path(next_value: str | None, fallback: str) -> str:
    candidate = (next_value or "").strip()
    if candidate.startswith("/") and not candidate.startswith("//"):
        return candidate
    return fallback


def _farm_health_summary(status_counts: dict[str, int]) -> tuple[str, str]:
    total = sum(status_counts.values())
    if total <= 0:
        return "yellow", "Sin datos"

    red_statuses = {
        CropRecord.HealthStatus.ALERTA_BROCA,
        CropRecord.HealthStatus.ALERTA_ROYA,
        CropRecord.HealthStatus.ESTRES_HIDRICO,
    }
    yellow_statuses = {
        CropRecord.HealthStatus.OBSERVACION,
        CropRecord.HealthStatus.SIN_REGISTRO,
    }

    red_count = sum(status_counts.get(status, 0) for status in red_statuses)
    yellow_count = sum(status_counts.get(status, 0) for status in yellow_statuses)

    if red_count:
        return "red", "En alerta"
    if yellow_count:
        return "yellow", "En observacion"
    return "green", "Estable"


def _parse_decimal_input(value, default: Decimal | None = None) -> Decimal | None:
    if value in (None, ""):
        return default
    try:
        return Decimal(str(value).strip().replace(",", "."))
    except Exception:
        return default


def _parse_json_body(request) -> dict:
    if not request.body:
        return {}
    try:
        return json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}


def _farms_geo_payload(farm_queryset, *, include_aerial: bool = False) -> list[dict]:
    qs = farm_queryset
    if include_aerial:
        qs = qs.prefetch_related(
            Prefetch(
                "aerial_maps",
                queryset=(
                    FarmAerialMap.objects.filter(status=FarmAerialMap.Status.READY)
                    .exclude(image="")
                    .order_by("-created_at", "-id")
                ),
                to_attr="_ready_aerial_maps",
            )
        )

    payload = []
    for farm in qs:
        item = {
            "id": farm.id,
            "name": farm.name,
            "location": farm.location,
            "latitude": farm.latitude,
            "longitude": farm.longitude,
            "area_polygon": farm.area_polygon,
        }
        if include_aerial:
            ready_maps = getattr(farm, "_ready_aerial_maps", []) or []
            item["aerial_map"] = _serialize_aerial(ready_maps[0]) if ready_maps else None
        payload.append(item)
    return payload


def _normalize_agronomy_library_name(library_name: str | None) -> str:
    cleaned = (library_name or "").strip()
    return cleaned or DEFAULT_AGRONOMY_LIBRARY_NAME


def _agronomy_library_slug(library_name: str) -> str:
    return slugify(_normalize_agronomy_library_name(library_name)) or "biblioteca"


def _build_agronomy_library_entries() -> list[dict]:
    entries_by_name: dict[str, dict] = {}
    for preset in DEFAULT_AGRONOMY_LIBRARY_PRESETS:
        entries_by_name[preset["name"]] = {
            "name": preset["name"],
            "slug": _agronomy_library_slug(preset["name"]),
            "description": preset["description"],
            "documents": [],
        }

    for document in AgronomyDocument.objects.select_related("uploaded_by").order_by(
        "library_name", "source_name", "title"
    ):
        library_name = _normalize_agronomy_library_name(document.library_name)
        if library_name not in entries_by_name:
            entries_by_name[library_name] = {
                "name": library_name,
                "slug": _agronomy_library_slug(library_name),
                "description": "Biblioteca personalizada subida por el cliente.",
                "documents": [],
            }
        entries_by_name[library_name]["documents"].append(document)

    ordered_entries = [entries_by_name[preset["name"]] for preset in DEFAULT_AGRONOMY_LIBRARY_PRESETS]
    preset_names = {preset["name"] for preset in DEFAULT_AGRONOMY_LIBRARY_PRESETS}
    custom_entries = sorted(
        [entry for name, entry in entries_by_name.items() if name not in preset_names],
        key=lambda entry: entry["name"].casefold(),
    )
    for entry in ordered_entries + custom_entries:
        entry["count"] = len(entry["documents"])
    return ordered_entries + custom_entries


def _resolve_agronomy_library_entry(library_entries: list[dict], raw_value: str | None) -> dict:
    selected = (raw_value or "").strip()
    if selected:
        for entry in library_entries:
            if entry["slug"] == selected or entry["name"] == selected:
                return entry
    return library_entries[0]


def _build_agronomy_chat_context(
    request,
    *,
    upload_form: AgronomyDocumentUploadForm | None = None,
    active_library_slug: str | None = None,
) -> dict:
    role = get_user_role(request.user)
    organizations = get_user_organizations(request.user)
    organization_queryset, show_org_filter = _org_context(role, organizations)
    farm_queryset = filter_farms_for_user(
        Farm.objects.select_related("organization").order_by("name"),
        request.user,
        role,
        organizations=organizations,
    )
    library_entries = _build_agronomy_library_entries()
    active_library = _resolve_agronomy_library_entry(
        library_entries,
        active_library_slug or request.GET.get("library"),
    )
    form = AgronomyChatForm(farm_queryset=farm_queryset)
    recent_recommendations = (
        AgronomyRecommendation.objects.select_related("farm", "crop_record", "created_by")
        .filter(farm__in=farm_queryset)
        .order_by("-created_at")[:6]
    )
    can_manage_library_documents = _can_manage(role)
    if upload_form is None and can_manage_library_documents:
        upload_form = AgronomyDocumentUploadForm(
            initial={
                "library_name": active_library["name"],
                "source_name": "Cliente",
            }
        )
    uploaded_count_raw = request.GET.get("uploaded")
    try:
        uploaded_count = int(uploaded_count_raw) if uploaded_count_raw else 0
    except ValueError:
        uploaded_count = 0
    current_user_id = request.user.id if request.user.is_authenticated else None
    library_docs_by_slug = {
        entry["slug"]: [
            {
                "id": doc.id,
                "title": doc.title,
                "source_name": doc.source_name or "",
                "summary": (doc.summary or "")[:120],
                "library_name": entry["name"],
                "library_slug": entry["slug"],
                "uploaded_by_id": doc.uploaded_by_id,
                "is_mine": bool(
                    current_user_id and doc.uploaded_by_id == current_user_id
                ),
            }
            for doc in entry["documents"]
        ]
        for entry in library_entries
    }
    return {
        "title": "Agronomo",
        "form": form,
        "farm_options": farm_queryset,
        "organization_options": organization_queryset,
        "show_org_filter": show_org_filter,
        "documents_available": AgronomyDocument.objects.count(),
        "library_count": len(library_entries),
        "library_entries": library_entries,
        "active_library": active_library,
        "library_docs_by_slug": library_docs_by_slug,
        "current_user_id": current_user_id,
        "recent_recommendations": recent_recommendations,
        "can_apply_tasks": _can_manage(role),
        "can_manage_library_documents": can_manage_library_documents,
        "upload_form": upload_form,
        "uploaded_count": uploaded_count,
    }


def _serialize_agronomy_recommendation(recommendation: AgronomyRecommendation) -> dict:
    return {
        "id": recommendation.id,
        "farm_id": recommendation.farm_id,
        "crop_record_id": recommendation.crop_record_id,
        "status": recommendation.status,
        "prompt": recommendation.prompt,
        "answer_text": recommendation.answer_text,
        "recommendations": recommendation.recommendation_data,
        "supporting_context": recommendation.supporting_context,
        "applied_task_ids": recommendation.applied_task_ids,
        "created_at": timezone.localtime(recommendation.created_at).isoformat(),
        "applied_at": (
            timezone.localtime(recommendation.applied_at).isoformat()
            if recommendation.applied_at
            else None
        ),
    }


@login_required
def home(request):
    role = get_user_role(request.user)
    user_orgs = get_user_organizations(request.user)
    if role == Role.ADMIN and not user_orgs.exists():
        return redirect(f"{reverse('organization_list')}?required=1")
    if role == Role.SUPER_ADMIN and not Organization.objects.exists():
        return redirect(f"{reverse('organization_list')}?required=1")
    return redirect("farm_list")


def _org_context(role, organizations):
    """Return (organization_queryset, show_organization) for the given role."""
    org_qs = Organization.objects.order_by("name") if role == Role.SUPER_ADMIN else organizations
    show = role == Role.SUPER_ADMIN or org_qs[:2].count() > 1
    return org_qs, show


@login_required
def farm_list(request):
    role = get_user_role(request.user)
    organizations = get_user_organizations(request.user)
    organization_queryset, show_org_filter = _org_context(role, organizations)
    selected_org_id = (request.GET.get("org") or "").strip()
    farm_pending_filter = Q(tasks__status__isnull=True) | ~Q(tasks__status__name__iexact="Listo")
    task_pending_filter = Q(status__isnull=True) | ~Q(status__name__iexact="Listo")
    farms_qs = filter_farms_for_user(
        Farm.objects.all(), request.user, role, organizations=organizations
    )
    if selected_org_id:
        try:
            selected_org = int(selected_org_id)
        except ValueError:
            selected_org = None
        if selected_org:
            if role == Role.SUPER_ADMIN:
                if Organization.objects.filter(pk=selected_org).exists():
                    farms_qs = farms_qs.filter(organization_id=selected_org)
            else:
                if organization_queryset.filter(pk=selected_org).exists():
                    farms_qs = farms_qs.filter(organization_id=selected_org)
    farms = list(
        farms_qs.annotate(pending_count=Count("tasks", filter=farm_pending_filter)).order_by("name")
    )
    farm_ids = [f.id for f in farms]
    # Conteo de plantas por finca y categoría
    plant_breakdown: dict[int, dict[str, int]] = {fid: {} for fid in farm_ids}
    plant_totals: dict[int, int] = {fid: 0 for fid in farm_ids}
    plant_health_counts: dict[int, dict[str, int]] = {fid: {} for fid in farm_ids}
    if farm_ids:
        rows = (
            CropRecord.objects.filter(farm_id__in=farm_ids)
            .values("farm_id", "category")
            .annotate(n=Count("id"))
        )
        for r in rows:
            fid = r["farm_id"]
            cat = r["category"] or "planta"
            plant_breakdown[fid][cat] = r["n"]
            plant_totals[fid] = plant_totals.get(fid, 0) + r["n"]

        health_rows = (
            CropRecord.objects.filter(farm_id__in=farm_ids)
            .values("farm_id", "health_status")
            .annotate(n=Count("id"))
        )
        for r in health_rows:
            fid = r["farm_id"]
            status = r["health_status"] or CropRecord.HealthStatus.SIN_REGISTRO
            plant_health_counts.setdefault(fid, {})[status] = r["n"]

    # Áreas de cultivo (subcuadros de color) por finca, para el mapa general.
    crop_areas_map: dict[int, list[dict]] = {fid: [] for fid in farm_ids}
    if farm_ids:
        area_rows = (
            CropRecord.objects.filter(
                farm_id__in=farm_ids,
                category=CropRecord.PlantCategory.CULTIVO,
            )
            .exclude(area_geojson__isnull=True)
            .only("id", "farm_id", "crop_name", "category", "area_color", "area_geojson")
        )
        for rec in area_rows:
            crop_areas_map.setdefault(rec.farm_id, []).append({
                "id": rec.id,
                "geojson": rec.area_geojson,
                "color": rec.color_or_default(),
                "name": rec.display_name,
                "category": rec.category,
                "detail_url": f"/cultivos/{rec.id}/",
            })

    # Tareas pendientes (top 5 por due_date)
    pending_tasks_map: dict[int, list[dict]] = {fid: [] for fid in farm_ids}
    if farm_ids:
        tq = (
            Task.objects.select_related("status", "assigned_to")
            .filter(farm_id__in=farm_ids)
            .filter(task_pending_filter)
            .order_by("farm_id", "due_date", "title")
        )
        for t in tq:
            arr = pending_tasks_map.setdefault(t.farm_id, [])
            if len(arr) >= 5:
                continue
            arr.append({
                "id": t.id,
                "title": t.title,
                "due_date": t.due_date.isoformat() if t.due_date else None,
                "assigned_to": t.assigned_to.username if t.assigned_to else None,
                "status": t.status.name if t.status else None,
            })

    farms_map = []
    for farm in farms:
        health_level, health_label = _farm_health_summary(plant_health_counts.get(farm.id, {}))
        farm.health_level = health_level
        farm.health_label = health_label
        farm.plants_count = plant_totals.get(farm.id, 0)
        if not farm.area_polygon and farm.latitude is None and farm.longitude is None:
            continue
        farms_map.append(
            {
                "id": farm.id,
                "name": farm.name,
                "latitude": farm.latitude,
                "longitude": farm.longitude,
                "polygon": farm.area_polygon,
                "detail_url": f"/fincas/{farm.id}/",
                "plants_count": farm.plants_count,
                "plants_by_category": plant_breakdown.get(farm.id, {}),
                "crop_areas": crop_areas_map.get(farm.id, []),
                "pending_tasks_count": farm.pending_count,
                "pending_tasks": pending_tasks_map.get(farm.id, []),
                "health_level": health_level,
                "health_label": health_label,
            }
        )
    return render(
        request,
        "fincas/farm_list.html",
        {
            "farms": farms,
            "farms_map": farms_map,
            "organization_options": organization_queryset,
            "show_org_filter": show_org_filter,
            "selected_org_id": selected_org_id,
        },
    )


def _harvester_queryset_for(role, organizations):
    qs = User.objects.filter(
        profile__role__in=[Role.COSECHADOR, Role.PEON, Role.PEON_ADMIN]
    )
    if role != Role.SUPER_ADMIN and organizations is not None:
        qs = qs.filter(profile__organizations__in=organizations).distinct()
    return qs.order_by("first_name", "username")


def _farm_org_user_queryset(farm):
    """Usuarios del registro de cosecha: cualquier miembro con acceso a la org de la finca
    (peon, cosechador, peon-admin, admin)."""
    allowed_roles = [Role.PEON, Role.COSECHADOR, Role.PEON_ADMIN, Role.ADMIN]
    if farm.organization_id is None:
        return User.objects.filter(profile__role__in=allowed_roles).distinct().order_by(
            "first_name", "username"
        )
    return (
        User.objects.filter(
            profile__role__in=allowed_roles,
            profile__organizations=farm.organization,
        )
        .distinct()
        .order_by("first_name", "username")
    )


@login_required
def farm_create(request):
    role = get_user_role(request.user)
    if not _can_manage(role):
        return HttpResponseForbidden("No tienes permiso para crear fincas.")
    organizations = get_user_organizations(request.user)
    if role != Role.SUPER_ADMIN and not organizations.exists():
        return redirect("organization_list")
    organization_queryset, show_organization = _org_context(role, organizations)
    harvester_queryset = _harvester_queryset_for(role, organizations)

    def _make_form(*args, **kwargs):
        f = FarmForm(
            *args,
            show_organization=show_organization,
            organization_queryset=organization_queryset,
            harvester_queryset=harvester_queryset,
            **kwargs,
        )
        if show_organization and role != Role.SUPER_ADMIN and "organization" in f.fields:
            f.fields["organization"].required = True
        return f

    if request.method == "POST":
        form = _make_form(request.POST)
        if form.is_valid():
            farm = form.save(commit=False)
            if role != Role.SUPER_ADMIN:
                if show_organization and form.cleaned_data.get("organization"):
                    farm.organization = form.cleaned_data["organization"]
                else:
                    farm.organization = organizations.first()
            farm.save()
            form.save_m2m()
            update_farm_geodata(farm)
            return redirect("farm_list")
    else:
        form = _make_form()
    return render(
        request,
        "fincas/farm_form.html",
        {
            "form": form,
            "title": "Nueva finca",
            "pending_tasks": None,
            "aerial_upload_chunk_bytes": _aerial_upload_chunk_bytes(),
            "aerial_upload_max_bytes": _aerial_upload_max_bytes(),
            "aerial_video_max_bytes": _aerial_video_max_bytes(),
        },
    )


@login_required
def farm_edit(request, pk: int):
    role = get_user_role(request.user)
    if not _can_manage(role):
        return HttpResponseForbidden("No tienes permiso para editar fincas.")
    organizations = get_user_organizations(request.user)
    farm = get_object_or_404(
        filter_farms_for_user(Farm.objects.all(), request.user, role, organizations=organizations), pk=pk
    )
    organization_queryset, show_organization = _org_context(role, organizations)
    harvester_queryset = _harvester_queryset_for(role, organizations)
    pending_filter = Q(status__isnull=True) | ~Q(status__name__iexact="Listo")
    pending_tasks = (
        Task.objects.select_related("status", "assigned_to")
        .filter(farm=farm)
        .filter(pending_filter)
        .order_by("due_date", "title")
    )

    def _make_form(*args, **kwargs):
        f = FarmForm(
            *args,
            show_organization=show_organization,
            organization_queryset=organization_queryset,
            harvester_queryset=harvester_queryset,
            **kwargs,
        )
        if show_organization and role != Role.SUPER_ADMIN and "organization" in f.fields:
            f.fields["organization"].required = True
        return f

    if request.method == "POST":
        form = _make_form(request.POST, instance=farm)
        if form.is_valid():
            farm = form.save(commit=False)
            if role != Role.SUPER_ADMIN:
                if show_organization and form.cleaned_data.get("organization"):
                    farm.organization = form.cleaned_data["organization"]
                elif organizations.exists():
                    farm.organization = organizations.first()
            farm.save()
            form.save_m2m()
            update_farm_geodata(farm)
            return redirect("farm_list")
    else:
        form = _make_form(instance=farm)
    return render(
        request,
        "fincas/farm_form.html",
        {
            "form": form,
            "title": "Editar todo",
            "pending_tasks": pending_tasks,
            "farm": farm,
            "aerial_upload_chunk_bytes": _aerial_upload_chunk_bytes(),
            "aerial_upload_max_bytes": _aerial_upload_max_bytes(),
            "aerial_video_max_bytes": _aerial_video_max_bytes(),
        },
    )


@login_required
def farm_detail(request, pk: int):
    role = get_user_role(request.user)
    farm = get_object_or_404(
        filter_farms_for_user(Farm.objects.all(), request.user, role), pk=pk
    )
    all_records = list(
        CropRecord.objects.filter(farm=farm)
        .prefetch_related("images", "scans", "points")
        .order_by("-planting_date", "-created_at", "-id")
    )
    plants_total = len(all_records)
    crop_records = all_records[:FARM_PLANTS_PAGE]
    plants_has_more = plants_total > FARM_PLANTS_PAGE
    plants_geo = [
        {
            "id": r.pk,
            "lat": float(r.latitude),
            "lon": float(r.longitude),
            "name": f"{r.get_category_display()} {r.display_name}",
            "url": f"/cultivos/{r.pk}/",
            "modal_url": f"/cultivos/{r.pk}/?modal=1",
            "marker_icon": r.marker_icon or "",
            "area_color": r.color_or_default(),
            "area_geojson": r.area_geojson,
            "points": [
                {
                    "id": p.id,
                    "lat": float(p.latitude),
                    "lon": float(p.longitude),
                    "is_estimated": p.is_estimated,
                }
                for p in r.points.all()
            ],
            "photo_url": (
                next((scan.image.url for scan in r.scans.all() if scan.image), "")
                or next((im.image.url for im in r.images.all() if im.image), "")
            ),
        }
        for r in all_records
        if r.latitude and r.longitude
    ]
    pending_filter = Q(status__isnull=True) | ~Q(status__name__iexact="Listo")
    pending_tasks = (
        Task.objects.select_related("status", "assigned_to")
        .filter(farm=farm)
        .filter(pending_filter)
        .order_by("due_date", "title")
    )
    all_tasks = (
        Task.objects.select_related("status", "assigned_to")
        .filter(farm=farm)
        .order_by("-created_at")
    )
    aerial_map = (
        farm.aerial_maps.filter(status=FarmAerialMap.Status.READY)
        .exclude(image="")
        .order_by("-created_at", "-id")
        .first()
    )
    aerial_map_data = _serialize_aerial(aerial_map) if aerial_map else None
    scans_3d = [_serialize_scan3d(s) for s in farm.scans_3d.all()]
    return render(
        request,
        "fincas/farm_detail.html",
        {
            "farm": farm,
            "crop_records": crop_records,
            "plants_total": plants_total,
            "plants_has_more": plants_has_more,
            "plants_geo": plants_geo,
            "pending_tasks": pending_tasks,
            "all_tasks": all_tasks,
            "aerial_map": aerial_map,
            "aerial_map_data": aerial_map_data,
            "scans_3d_data": scans_3d,
            "title": "Detalle de finca",
        },
    )


@login_required
def farm_plants_more(request, pk: int):
    """Devuelve el siguiente lote de filas del inventario (carga incremental)."""
    role = get_user_role(request.user)
    farm = get_object_or_404(
        filter_farms_for_user(Farm.objects.all(), request.user, role), pk=pk
    )
    try:
        offset = max(0, int(request.GET.get("offset", 0)))
    except (TypeError, ValueError):
        offset = 0
    qs = (
        CropRecord.objects.filter(farm=farm)
        .prefetch_related("images", "scans")
        .order_by("-planting_date", "-created_at", "-id")
    )
    total = qs.count()
    records = list(qs[offset:offset + FARM_PLANTS_PAGE])
    has_more = total > offset + FARM_PLANTS_PAGE
    html = render_to_string(
        "fincas/_plant_inventory_items.html",
        {
            "records": records,
            "can_manage_farms": _can_manage(role),
            "next_url": reverse("farm_detail", kwargs={"pk": farm.id}),
        },
        request=request,
    )
    return JsonResponse({
        "ok": True,
        "html": html,
        "has_more": has_more,
        "next_offset": offset + len(records),
    })


@login_required
def plant_list(request):
    role = get_user_role(request.user)
    farm_options = filter_farms_for_user(
        Farm.objects.select_related("organization").order_by("name"),
        request.user,
        role,
    )
    selected_farm_id = (request.GET.get("farm") or "").strip()
    records = CropRecord.objects.select_related("farm", "created_by").prefetch_related("images")
    records = records.filter(farm__in=farm_options)
    if selected_farm_id:
        try:
            selected_farm = int(selected_farm_id)
        except ValueError:
            selected_farm = None
        if selected_farm and farm_options.filter(pk=selected_farm).exists():
            records = records.filter(farm_id=selected_farm)
        else:
            selected_farm_id = ""
    return render(
        request,
        "fincas/plant_list.html",
        {
            "records": records,
            "farm_options": farm_options,
            "selected_farm_id": selected_farm_id,
            "title": "Plantas",
        },
    )


@login_required
def plant_detail(request, pk: int):
    role = get_user_role(request.user)
    farm_qs = filter_farms_for_user(Farm.objects.all(), request.user, role)
    record = get_object_or_404(
        CropRecord.objects.select_related("farm", "created_by").prefetch_related(
            "images", "scans", "scans__created_by", "agronomy_recommendations",
            "care_events", "care_events__created_by",
        ).filter(farm__in=farm_qs),
        pk=pk,
    )
    modal_mode = request.GET.get("modal") == "1"
    plant_edit_choices = {
        "category": list(CropRecord.PlantCategory.choices),
        "phenological_stage": list(CropRecord.PhenologicalStage.choices),
        "shade_level": list(CropRecord.ShadeLevel.choices),
        "health_status": list(CropRecord.HealthStatus.choices),
    }
    aerial_map = (
        record.farm.aerial_maps.filter(status=FarmAerialMap.Status.READY)
        .exclude(image="")
        .order_by("-created_at", "-id")
        .first()
    )
    aerial_map_data = _serialize_aerial(aerial_map) if aerial_map else None

    # Métricas de cuidado personalizadas
    from .care_catalog import CARE_METRIC_CATALOG
    from django.templatetags.static import static as static_url
    custom_metrics = []
    for m in record.care_metrics.all():
        custom_metrics.append({
            "id": m.id,
            "slug": m.slug,
            "name": m.name,
            "icon_url": static_url(m.icon_path) if m.icon_path else "",
            "frequency_days": m.frequency_days,
            "last_event_date": m.last_event_date.isoformat() if m.last_event_date else None,
            "age_pct": m.age_pct(),
            "days_remaining": m.days_remaining(),
            "is_visible": m.is_visible,
        })
    existing_slugs = {m["slug"] for m in custom_metrics}
    care_catalog_entries = [
        {**entry, "icon_url": static_url(f"fincas/images/care/{entry['slug']}.png"), "in_use": entry["slug"] in existing_slugs}
        for entry in CARE_METRIC_CATALOG
    ]

    # Bitácora unificada: fotos sin IA + scans BotScora (foto + IA) + chat recomendaciones
    recommendation_entries = []
    for scan in record.scans.all():
        recommendation_entries.append({
            "kind": "scan",
            "id": scan.id,
            "created_at": scan.created_at,
            "created_by": scan.created_by,
            "image_url": scan.image.url if scan.image else "",
            "answer_text": scan.ai_text or "",
            "ai_model": scan.ai_model or "",
            "ai_tasks": [t for t in (scan.ai_tasks or []) if not t.get("dismissed") and not t.get("task_id")],
            "context_snapshot": scan.context_snapshot or {},
            "task_create_url": reverse("plant_scan_task_create", args=[record.id, scan.id]),
            "task_dismiss_url": reverse("plant_scan_task_dismiss", args=[record.id, scan.id]),
        })
    for img in record.images.all():
        recommendation_entries.append({
            "kind": "photo",
            "id": img.id,
            "created_at": img.uploaded_at,
            "created_by": None,
            "image_url": img.image.url if img.image else "",
        })
    for rec in record.agronomy_recommendations.all():
        recommendation_entries.append({
            "kind": "chat",
            "id": rec.id,
            "created_at": rec.created_at,
            "created_by": rec.created_by,
            "prompt": rec.prompt or "",
            "answer_text": rec.answer_text or "",
            "status": rec.get_status_display(),
            "applied_at": rec.applied_at,
            "delete_url": reverse("agronomy_recommendation_delete", args=[rec.id]),
        })
    for evt in record.care_events.all():
        if evt.event_type != CareEvent.EventType.ABONO:
            continue
        recommendation_entries.append({
            "kind": "abono",
            "id": evt.id,
            "created_at": evt.created_at,
            "created_by": evt.created_by,
            "event_date": evt.event_date,
            "fertilizer_type_display": evt.get_fertilizer_type_display() if evt.fertilizer_type else "",
            "npk_display": evt.npk_display(),
            "objective": evt.objective,
            "note": evt.note,
        })
    recommendation_entries.sort(key=lambda e: e["created_at"], reverse=True)
    plant_photo_entries = [entry for entry in recommendation_entries if entry.get("image_url")]

    plant_points = [
        {
            "id": p.id,
            "lat": float(p.latitude),
            "lon": float(p.longitude),
            "is_estimated": p.is_estimated,
        }
        for p in record.points.all()
    ]
    return render(
        request,
        "fincas/plant_detail.html",
        {
            "record": record,
            "farm": record.farm,
            "title": record.display_name,
            "hide_chrome": modal_mode,
            "modal_mode": modal_mode,
            "plant_edit_choices": plant_edit_choices,
            "plant_points": plant_points,
            "is_cultivo": record.category == CropRecord.PlantCategory.CULTIVO,
            "aerial_map_data": aerial_map_data,
            "recommendation_entries": recommendation_entries,
            "plant_photo_entries": plant_photo_entries,
            "custom_metrics": custom_metrics,
            "care_catalog_entries": care_catalog_entries,
        },
    )


@login_required
def crop_record_create(request):
    role = get_user_role(request.user)
    if not _can_manage(role):
        return HttpResponseForbidden("No tienes permiso para crear plantas.")
    farm_queryset = filter_farms_for_user(Farm.objects.order_by("name"), request.user, role)
    fallback_path = reverse("plant_list")
    initial = {}
    selected_farm = None
    farm_id = request.GET.get("farm_id")
    if farm_id:
        try:
            farm_id_value = int(farm_id)
        except ValueError:
            farm_id_value = None
        if farm_id_value:
            selected_farm = farm_queryset.filter(pk=farm_id_value).first()
    elif farm_queryset.count() == 1:
        selected_farm = farm_queryset.first()

    if selected_farm:
        initial["farm"] = selected_farm
        if selected_farm.location:
            initial["location_detail"] = selected_farm.location
    keep_farm_selection = request.method == "POST" or selected_farm is not None
    if request.method == "POST":
        form = CropRecordForm(request.POST, request.FILES, farm_queryset=farm_queryset)
        if form.is_valid():
            record = form.save(commit=False)
            record.created_by = request.user
            record.save()
            form.sync_area(record)
            images = form.cleaned_data.get("images") or []
            if not images:
                images = _camera_image_fallback_files(request.POST)
            _save_crop_images(record, images)
            next_path = _safe_next_path(request.POST.get("next"), fallback_path)
            return redirect(next_path)
    else:
        form = CropRecordForm(initial=initial, farm_queryset=farm_queryset)
    farms_geo = _farms_geo_payload(farm_queryset, include_aerial=True)
    next_url = _safe_next_path(request.POST.get("next") or request.GET.get("next"), fallback_path)
    modal_mode = (request.GET.get("modal") == "1") or (request.POST.get("modal") == "1")
    return render(
        request,
        "fincas/crop_record_form.html",
        {
            "form": form,
            "title": "Nueva planta",
            "record": None,
            "next_url": next_url,
            "cancel_url": next_url,
            "farms_geo": farms_geo,
            "keep_farm_selection": keep_farm_selection,
            "auto_today_on_reveal": request.method != "POST",
            "show_crop_form_details": request.method == "POST",
            "record_mode_value": form["record_mode"].value() or "",
            "hide_chrome": modal_mode,
            "modal_mode": modal_mode,
        },
    )


@login_required
def crop_record_edit(request, pk: int):
    role = get_user_role(request.user)
    if not _can_manage(role):
        return HttpResponseForbidden("No tienes permiso para editar plantas.")
    record = get_object_or_404(
        CropRecord.objects.select_related("farm").prefetch_related("images"),
        pk=pk,
    )
    fallback_path = reverse("plant_list")
    farm_queryset = filter_farms_for_user(Farm.objects.order_by("name"), request.user, role)
    if not farm_queryset.filter(pk=record.farm_id).exists():
        return HttpResponseForbidden("No tienes permiso para editar esta planta.")
    if request.method == "POST":
        form = CropRecordForm(
            request.POST, request.FILES, instance=record, farm_queryset=farm_queryset
        )
        if form.is_valid():
            record = form.save()
            form.sync_area(record)
            images = form.cleaned_data.get("images") or []
            if not images:
                images = _camera_image_fallback_files(request.POST)
            _save_crop_images(record, images)
            next_path = _safe_next_path(request.POST.get("next"), fallback_path)
            return redirect(next_path)
    else:
        form = CropRecordForm(instance=record, farm_queryset=farm_queryset)
    farms_geo = _farms_geo_payload(farm_queryset, include_aerial=True)
    next_url = _safe_next_path(
        request.POST.get("next") or request.GET.get("next"),
        reverse("farm_detail", kwargs={"pk": record.farm_id}),
    )
    return render(
        request,
        "fincas/crop_record_form.html",
        {
            "form": form,
            "title": "Editar planta",
            "record": record,
            "next_url": next_url,
            "cancel_url": next_url,
            "farms_geo": farms_geo,
            "keep_farm_selection": True,
            "auto_today_on_reveal": False,
            "show_crop_form_details": True,
            "record_mode_value": form["record_mode"].value() or "",
        },
    )


@require_POST
@login_required
def crop_record_delete(request, pk: int):
    role = get_user_role(request.user)
    if not _can_manage(role):
        return HttpResponseForbidden("No tienes permiso para eliminar plantas.")
    record = get_object_or_404(
        CropRecord.objects.select_related("farm"), pk=pk
    )
    farm_queryset = filter_farms_for_user(Farm.objects.all(), request.user, role)
    if not farm_queryset.filter(pk=record.farm_id).exists():
        return HttpResponseForbidden("No tienes permiso para eliminar esta planta.")
    next_path = _safe_next_path(
        request.POST.get("next"), reverse("farm_detail", kwargs={"pk": record.farm_id})
    )
    record.delete()
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True})
    return redirect(next_path)


def _botscora_context_snapshot(record: CropRecord) -> dict:
    """Captura el estado de cuidados al momento de crear la bitácora."""
    try:
        summary = record.care_summary()
    except Exception:
        summary = {}
    water = summary.get("water") or {}
    fertilizer = summary.get("fertilizer") or {}
    pruning = summary.get("pruning") or {}
    return {
        "crop_name": record.crop_name or "",
        "species_name": record.species_name or "",
        "variety_name": record.variety_name or "",
        "phenological_stage": record.get_phenological_stage_display() or "",
        "health_status": record.get_health_status_display() or "",
        "shade_level": record.get_shade_level_display() or "",
        "location_detail": record.location_detail or "",
        "size": float(record.size) if record.size is not None else None,
        "water_health_pct": water.get("health"),
        "water_last_date": water.get("last_date"),
        "water_days_since": water.get("days_since"),
        "water_frequency_days": water.get("frequency_days"),
        "rain_reset_date": water.get("rain_reset_date"),
        "fertilizer_health_pct": fertilizer.get("health"),
        "fertilizer_last_date": fertilizer.get("last_date"),
        "fertilizer_days_since": fertilizer.get("days_since"),
        "fertilizer_frequency_days": fertilizer.get("frequency_days"),
        "pruning_age_pct": pruning.get("age_pct"),
        "pruning_moon_quality_pct": pruning.get("moon_quality_pct"),
        "pruning_last_date": pruning.get("last_date"),
        "pruning_frequency_days": pruning.get("frequency_days"),
        "moon_phase": pruning.get("moon_phase"),
    }


def _botscora_prompt(record: CropRecord, snapshot: dict | None = None) -> str:
    today = timezone.now().date().isoformat()
    snap = snapshot or _botscora_context_snapshot(record)
    bits = [
        f"BotScora del {today} para la planta #{record.id}.",
        f"Cultivo: {record.crop_name or 'sin nombre'}.",
        f"Especie: {record.species_name or 'no indicada'}.",
        f"Variedad: {record.variety_name or 'no indicada'}.",
        f"Etapa fenológica: {record.get_phenological_stage_display() or 'no indicada'}.",
        f"Sanidad declarada: {record.get_health_status_display() or 'no indicada'}.",
        f"Ubicación: {record.location_detail or 'no indicada'}.",
    ]
    # Estado de cuidados al momento del scan
    if snap.get("water_last_date"):
        bits.append(
            f"Última riega: {snap['water_last_date']}"
            + (f" (hace {snap['water_days_since']} días)" if snap.get("water_days_since") is not None else "")
            + f" — frecuencia cada {snap.get('water_frequency_days') or '-'} días — vida {snap.get('water_health_pct')}%."
        )
    if snap.get("rain_reset_date"):
        bits.append(f"Última lluvia ≥50mm: {snap['rain_reset_date']} (cuenta como riega).")
    if snap.get("fertilizer_last_date"):
        bits.append(
            f"Última fertilización: {snap['fertilizer_last_date']}"
            + (f" (hace {snap['fertilizer_days_since']} días)" if snap.get("fertilizer_days_since") is not None else "")
            + f" — frecuencia cada {snap.get('fertilizer_frequency_days') or '-'} días — vida {snap.get('fertilizer_health_pct')}%."
        )
    if snap.get("pruning_last_date"):
        bits.append(
            f"Última poda: {snap['pruning_last_date']} — "
            f"avance hacia próxima poda {snap.get('pruning_age_pct')}% "
            f"(frecuencia cada {snap.get('pruning_frequency_days') or '-'} días). "
            f"Calidad lunar para podar: {snap.get('pruning_moon_quality_pct')}% — fase actual {snap.get('moon_phase')}."
        )
    bits.append(
        "El usuario acaba de tomar una foto a esta planta. "
        "Genera entre 2 y 5 tareas accionables como una lista to-do. "
        "Responde SOLO con un bloque JSON con la forma:\n"
        '```json\n{"resumen": "frase corta", "tareas": ['
        '{"titulo": "...", "detalle": "...", "dias_para_realizar": 3}'
        ']}\n```\n'
        "Cada tarea debe tener titulo (≤80 chars), detalle (≤300 chars) y "
        "dias_para_realizar (entero, días desde hoy en que conviene hacerla). "
        "El JSON debe estar embebido en un bloque ```json```. Después puedes "
        "añadir comentarios en texto libre si querés."
    )
    return "\n".join(bits)


def _extract_botscora_tasks(answer_text: str) -> list[dict]:
    """Extrae la lista de tareas del JSON embebido en la respuesta del agente.

    Es tolerante a variaciones de claves que devuelven distintos modelos
    (titulo/title/tarea/descripción, detalle/motivación/motivo, etc.).
    """
    import re
    if not answer_text:
        return []

    candidates = []
    for m in re.finditer(r"```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```", answer_text, re.DOTALL):
        candidates.append(m.group(1))
    if not candidates:
        m = re.search(r"(\{.*\"tareas\".*\}|\[\s*\{.*\}\s*\])", answer_text, re.DOTALL)
        if m:
            candidates.append(m.group(1))

    raw_tasks = None
    for cand in candidates:
        try:
            payload = json.loads(cand)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(payload, list):
            raw_tasks = payload
            break
        if isinstance(payload, dict):
            for key in ("tareas", "tasks", "todo", "todos", "items", "lista"):
                if isinstance(payload.get(key), list):
                    raw_tasks = payload[key]
                    break
            if raw_tasks is not None:
                break
    if not isinstance(raw_tasks, list):
        return []

    title_keys = ("titulo", "título", "title", "tarea", "nombre", "accion", "acción")
    detail_keys = ("detalle", "description", "descripcion", "descripción", "motivación", "motivacion", "motivo", "nota", "razon", "razón")
    days_keys = ("dias_para_realizar", "dias", "días", "days", "plazo", "dias_plazo")

    def _pick(d, keys):
        for k in keys:
            if d.get(k):
                return d[k]
        return ""

    out = []
    for idx, t in enumerate(raw_tasks):
        if isinstance(t, str):
            title = t.strip()[:140]
            detail = ""
            days = 0
        elif isinstance(t, dict):
            title = str(_pick(t, title_keys)).strip()[:140]
            detail = str(_pick(t, detail_keys)).strip()[:500]
            days_raw = _pick(t, days_keys) or 0
            try:
                days = max(0, min(365, int(float(days_raw))))
            except (TypeError, ValueError):
                days = 0
            # Si no hay título pero sí detalle, usar detalle como título
            if not title and detail:
                title = detail[:140]
                detail = ""
        else:
            continue
        if not title:
            continue
        out.append({
            "id": idx,
            "titulo": title,
            "detalle": detail,
            "dias_para_realizar": days,
            "task_id": None,
        })
    return out


@require_POST
@login_required
def plant_scan_create(request, pk: int):
    role = get_user_role(request.user)
    if not _can_manage(role):
        return JsonResponse(
            {"error": "No tienes permiso para escanear plantas."}, status=403
        )
    record = get_object_or_404(
        CropRecord.objects.select_related("farm"), pk=pk
    )
    farm_queryset = filter_farms_for_user(Farm.objects.all(), request.user, role)
    if not farm_queryset.filter(pk=record.farm_id).exists():
        return JsonResponse(
            {"error": "No tienes permiso para esta planta."}, status=403
        )

    image = request.FILES.get("image")
    if not image:
        return JsonResponse({"error": "Falta la foto."}, status=400)

    snapshot = _botscora_context_snapshot(record)
    scan = PlantScan.objects.create(
        record=record,
        image=image,
        created_by=request.user if request.user.is_authenticated else None,
        context_snapshot=snapshot,
    )

    agent_response = call_host_agronomy_agent(
        farm=record.farm,
        prompt=_botscora_prompt(record, snapshot=snapshot),
        crop_records=[record],
        selected_record=record,
        forecasts=[],
        recommendations=[],
        documents=[],
    )
    agent_ok = bool(
        agent_response
        and agent_response.get("ok")
        and agent_response.get("answer_text")
    )
    if agent_ok:
        scan.ai_text = agent_response["answer_text"]
        scan.ai_model = agent_response.get("model") or ""
        scan.ai_tasks = _extract_botscora_tasks(scan.ai_text)
        scan.save(update_fields=["ai_text", "ai_model", "ai_tasks"])
    else:
        # Guardar mensaje legible para que la entrada no quede vacía
        if agent_response is None:
            scan.ai_text = (
                "La foto quedó guardada en la bitácora, pero la IA no está "
                "configurada en este servidor."
            )
        else:
            scan.ai_text = (
                "La foto quedó guardada en la bitácora, pero la IA no respondió "
                "esta vez. Intenta de nuevo en unos minutos."
            )
        scan.save(update_fields=["ai_text"])

    return JsonResponse(
        {
            "id": scan.id,
            "image_url": scan.image.url,
            "ai_text": scan.ai_text,
            "ai_model": scan.ai_model,
            "ai_tasks": scan.ai_tasks or [],
            "created_at": scan.created_at.isoformat(),
            "agent_configured": agent_response is not None,
            "agent_ok": agent_ok,
            "agent_error": "La IA no respondió esta vez." if agent_response and not agent_ok else "",
        }
    )


@require_POST
@login_required
def plant_care_metric_create(request, pk: int):
    """Crea una métrica de cuidado personalizada para una planta."""
    from .care_catalog import CARE_METRIC_BY_SLUG, icon_path_for_slug

    record, err = _plant_for_user_or_403(request, pk)
    if err:
        return err
    if not _can_manage(get_user_role(request.user)):
        return JsonResponse({"error": "No autorizado"}, status=403)
    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido"}, status=400)
    slug = (payload.get("slug") or "").strip()
    if slug not in CARE_METRIC_BY_SLUG:
        return JsonResponse({"error": "Slug no reconocido"}, status=400)
    if record.care_metrics.filter(slug=slug).exists():
        return JsonResponse({"error": "Esta métrica ya está agregada"}, status=400)
    catalog_entry = CARE_METRIC_BY_SLUG[slug]
    name = (payload.get("name") or catalog_entry["name"]).strip()[:80]
    try:
        freq = int(payload.get("frequency_days") or 30)
    except (TypeError, ValueError):
        freq = 30
    freq = max(1, min(365, freq))
    metric = PlantCareMetric.objects.create(
        record=record,
        slug=slug,
        name=name,
        icon_path=icon_path_for_slug(slug),
        frequency_days=freq,
    )
    return JsonResponse({
        "ok": True,
        "metric": {
            "id": metric.id,
            "slug": metric.slug,
            "name": metric.name,
            "icon_path": metric.icon_path,
            "frequency_days": metric.frequency_days,
            "age_pct": metric.age_pct(),
            "days_remaining": metric.days_remaining(),
            "last_event_date": metric.last_event_date.isoformat() if metric.last_event_date else None,
        },
    })


@require_POST
@login_required
def plant_care_visibility_api(request, pk: int):
    """Toggle visibilidad de una métrica built-in (water/fertilizer/pruning)."""
    record, err = _plant_for_user_or_403(request, pk)
    if err:
        return err
    if not _can_manage(get_user_role(request.user)):
        return JsonResponse({"error": "No autorizado"}, status=403)
    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido"}, status=400)
    field_map = {
        "water": "water_visible",
        "fertilizer": "fertilizer_visible",
        "pruning": "pruning_visible",
    }
    metric = (payload.get("metric") or "").strip().lower()
    if metric not in field_map:
        return JsonResponse({"error": "metric inválido"}, status=400)
    field = field_map[metric]
    visible = bool(payload.get("visible"))
    setattr(record, field, visible)
    record.save(update_fields=[field])
    return JsonResponse({"ok": True, "metric": metric, "visible": visible})


@require_POST
@login_required
def plant_care_metric_toggle(request, pk: int, metric_id: int):
    """Toggle visibilidad de una métrica personalizada."""
    record, err = _plant_for_user_or_403(request, pk)
    if err:
        return err
    if not _can_manage(get_user_role(request.user)):
        return JsonResponse({"error": "No autorizado"}, status=403)
    metric = get_object_or_404(PlantCareMetric, pk=metric_id, record=record)
    metric.is_visible = not metric.is_visible
    metric.save(update_fields=["is_visible"])
    return JsonResponse({"ok": True, "visible": metric.is_visible})


@require_POST
@login_required
def plant_care_metric_delete(request, pk: int, metric_id: int):
    record, err = _plant_for_user_or_403(request, pk)
    if err:
        return err
    if not _can_manage(get_user_role(request.user)):
        return JsonResponse({"error": "No autorizado"}, status=403)
    metric = get_object_or_404(PlantCareMetric, pk=metric_id, record=record)
    metric.delete()
    return JsonResponse({"ok": True})


@require_POST
@login_required
def plant_care_metric_event(request, pk: int, metric_id: int):
    """Registra un evento (resetea last_event_date a hoy o a una fecha enviada)."""
    record, err = _plant_for_user_or_403(request, pk)
    if err:
        return err
    if not _can_manage(get_user_role(request.user)):
        return JsonResponse({"error": "No autorizado"}, status=403)
    metric = get_object_or_404(PlantCareMetric, pk=metric_id, record=record)
    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        payload = {}
    event_date_raw = (payload.get("event_date") or "").strip()
    if event_date_raw:
        try:
            event_date = date.fromisoformat(event_date_raw)
        except ValueError:
            return JsonResponse({"error": "event_date inválido"}, status=400)
    else:
        event_date = timezone.now().date()
    metric.last_event_date = event_date
    metric.save(update_fields=["last_event_date"])
    return JsonResponse({
        "ok": True,
        "metric": {
            "id": metric.id,
            "age_pct": metric.age_pct(),
            "days_remaining": metric.days_remaining(),
            "last_event_date": metric.last_event_date.isoformat(),
        },
    })


@require_POST
@login_required
def plant_care_metric_update(request, pk: int, metric_id: int):
    """Actualiza la frecuencia de una métrica personalizada."""
    record, err = _plant_for_user_or_403(request, pk)
    if err:
        return err
    if not _can_manage(get_user_role(request.user)):
        return JsonResponse({"error": "No autorizado"}, status=403)
    metric = get_object_or_404(PlantCareMetric, pk=metric_id, record=record)
    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido"}, status=400)
    update_fields = []
    if "frequency_days" in payload:
        try:
            freq = int(payload["frequency_days"])
        except (TypeError, ValueError):
            return JsonResponse({"error": "frequency_days inválido"}, status=400)
        if freq < 1 or freq > 365:
            return JsonResponse({"error": "frequency_days fuera de rango"}, status=400)
        metric.frequency_days = freq
        update_fields.append("frequency_days")
    if "name" in payload:
        name = str(payload["name"]).strip()[:80]
        if name:
            metric.name = name
            update_fields.append("name")
    if update_fields:
        metric.save(update_fields=update_fields)
    return JsonResponse({"ok": True, "frequency_days": metric.frequency_days, "name": metric.name})


@require_POST
@login_required
def plant_scan_task_create(request, pk: int, scan_id: int):
    """Convierte un item del to-do de una bitácora en una Task."""
    role = get_user_role(request.user)
    if not _can_manage(role):
        return JsonResponse({"error": "No autorizado"}, status=403)
    record = get_object_or_404(
        CropRecord.objects.select_related("farm"), pk=pk
    )
    if not filter_farms_for_user(Farm.objects.filter(pk=record.farm_id), request.user, role).exists():
        return JsonResponse({"error": "No autorizado"}, status=403)
    scan = get_object_or_404(PlantScan, pk=scan_id, record=record)
    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido"}, status=400)
    try:
        item_idx = int(payload.get("task_index"))
    except (TypeError, ValueError):
        return JsonResponse({"error": "task_index inválido"}, status=400)
    tasks = list(scan.ai_tasks or [])
    if item_idx < 0 or item_idx >= len(tasks):
        return JsonResponse({"error": "task_index fuera de rango"}, status=400)
    item = tasks[item_idx]
    if item.get("task_id"):
        return JsonResponse({"error": "Ya existe una tarea creada para este item"}, status=400)
    title = (item.get("titulo") or "").strip()[:140]
    if not title:
        return JsonResponse({"error": "Item sin título"}, status=400)
    detail = (item.get("detalle") or "").strip()
    try:
        days = int(item.get("dias_para_realizar") or 0)
    except (TypeError, ValueError):
        days = 0
    due = (timezone.now().date() + timedelta(days=max(0, days)))
    task = Task.objects.create(
        title=title,
        description=detail,
        farm=record.farm,
        due_date=due,
        scheduled_date=due,
        assigned_to=request.user,
    )
    tasks[item_idx] = {**item, "task_id": task.id}
    scan.ai_tasks = tasks
    scan.save(update_fields=["ai_tasks"])
    return JsonResponse({
        "ok": True,
        "task_id": task.id,
        "task_index": item_idx,
        "due_date": due.isoformat(),
    })


@require_POST
@login_required
def plant_scan_task_dismiss(request, pk: int, scan_id: int):
    """Descarta una propuesta de tarea de la bitácora sin crear la Task."""
    role = get_user_role(request.user)
    if not _can_manage(role):
        return JsonResponse({"error": "No autorizado"}, status=403)
    record = get_object_or_404(
        CropRecord.objects.select_related("farm"), pk=pk
    )
    if not filter_farms_for_user(Farm.objects.filter(pk=record.farm_id), request.user, role).exists():
        return JsonResponse({"error": "No autorizado"}, status=403)
    scan = get_object_or_404(PlantScan, pk=scan_id, record=record)
    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido"}, status=400)
    try:
        item_idx = int(payload.get("task_index"))
    except (TypeError, ValueError):
        return JsonResponse({"error": "task_index inválido"}, status=400)
    tasks = list(scan.ai_tasks or [])
    if item_idx < 0 or item_idx >= len(tasks):
        return JsonResponse({"error": "task_index fuera de rango"}, status=400)
    item = tasks[item_idx]
    if item.get("task_id"):
        return JsonResponse({"error": "No se puede ignorar una propuesta con tarea creada"}, status=400)
    tasks[item_idx] = {**item, "dismissed": True}
    scan.ai_tasks = tasks
    scan.save(update_fields=["ai_tasks"])
    return JsonResponse({"ok": True, "task_index": item_idx})


@login_required
def agronomy_chat(request):
    role = get_user_role(request.user)
    if request.method == "POST" and request.POST.get("action") == "upload_library_document":
        if not _can_manage(role):
            return HttpResponseForbidden("No tienes permiso para cargar archivos en la biblioteca.")
        upload_form = AgronomyDocumentUploadForm(request.POST, request.FILES)
        active_library_slug = _agronomy_library_slug(request.POST.get("library_name"))
        if upload_form.is_valid():
            created_documents = upload_form.save(user=request.user)
            library_slug = _agronomy_library_slug(created_documents[0].library_name)
            return redirect(f"{reverse('agronomy_chat')}?library={library_slug}&uploaded={len(created_documents)}")
        return render(
            request,
            "fincas/agronomo_chat.html",
            _build_agronomy_chat_context(
                request,
                upload_form=upload_form,
                active_library_slug=active_library_slug,
            ),
        )
    return render(
        request,
        "fincas/agronomo_chat.html",
        _build_agronomy_chat_context(request),
    )


@login_required
def agronomy_context_api(request, pk: int):
    role = get_user_role(request.user)
    farm = get_object_or_404(
        filter_farms_for_user(Farm.objects.all(), request.user, role),
        pk=pk,
    )
    forecasts = list(
        FarmWeatherForecast.objects.filter(farm=farm).order_by("forecast_date")[:7]
    )
    crop_records = list(
        CropRecord.objects.filter(farm=farm).order_by("location_detail", "id")[:20]
    )
    today = timezone.localdate()
    tasks_qs = Task.objects.filter(farm=farm).select_related("status", "assigned_to")
    pending_tasks_qs = tasks_qs.exclude(status__name__iexact="Listo")
    next_tasks = list(
        pending_tasks_qs.filter(
            Q(scheduled_date__gte=today) | Q(due_date__gte=today) | Q(scheduled_date__isnull=True, due_date__isnull=True)
        )
        .order_by(
            "scheduled_date",
            "due_date",
            "-created_at",
        )[:3]
    )
    overdue_count = pending_tasks_qs.filter(
        Q(due_date__lt=today) | Q(scheduled_date__lt=today, due_date__isnull=True)
    ).count()
    last_harvest = (
        HarvestReport.objects.filter(farm=farm)
        .order_by("-report_date", "-created_at")
        .first()
    )
    operations = {
        "tasks_pending_count": pending_tasks_qs.count(),
        "tasks_overdue_count": overdue_count,
        "crop_record_count": CropRecord.objects.filter(farm=farm).count(),
        "next_tasks": [
            {
                "id": task.id,
                "title": task.title,
                "scheduled_date": task.scheduled_date.isoformat() if task.scheduled_date else None,
                "due_date": task.due_date.isoformat() if task.due_date else None,
                "status": task.status.name if task.status else "",
                "assignee": (
                    task.assigned_to.get_full_name() or task.assigned_to.username
                    if task.assigned_to
                    else ""
                ),
            }
            for task in next_tasks
        ],
        "last_harvest": (
            {
                "date": last_harvest.report_date.isoformat(),
                "quantity": str(last_harvest.quantity or ""),
                "unit": last_harvest.unit,
                "days_ago": (today - last_harvest.report_date).days,
            }
            if last_harvest
            else None
        ),
    }
    return JsonResponse(
        {
            "farm": {
                "id": farm.id,
                "name": farm.name,
                "location": farm.location,
                "elevation": str(farm.elevation or ""),
                "latitude": str(farm.latitude or ""),
                "longitude": str(farm.longitude or ""),
                "current_temp_c": str(farm.climate_temp_c or ""),
                "current_humidity": farm.climate_humidity,
                "current_precip_mm": str(farm.climate_precip_mm or ""),
                "climate_updated_at": (
                    timezone.localtime(farm.climate_updated_at).isoformat()
                    if farm.climate_updated_at
                    else None
                ),
            },
            "crop_records": [
                {
                    "id": record.id,
                    "display_name": record.display_name,
                    "crop_name": record.crop_name,
                    "category": record.category,
                    "species_name": record.species_name,
                    "variety_name": record.variety_name,
                    "phenological_stage": record.phenological_stage,
                    "health_status": record.health_status,
                    "location_detail": record.location_detail,
                }
                for record in crop_records
            ],
            "forecast": [
                {
                    "date": item.forecast_date.isoformat(),
                    "temp_min_c": str(item.temp_min_c or ""),
                    "temp_max_c": str(item.temp_max_c or ""),
                    "precipitation_mm": str(item.precipitation_mm or ""),
                    "wind_kph": str(item.wind_kph or ""),
                    "weather_code": item.weather_code,
                }
                for item in forecasts
            ],
            "operations": operations,
        }
    )


@require_POST
@login_required
def agronomy_recommend_api(request):
    role = get_user_role(request.user)
    payload = _parse_json_body(request)
    farm_id = payload.get("farm_id") or request.POST.get("farm")
    prompt = (payload.get("prompt") or request.POST.get("prompt") or "").strip()
    raw_library = payload.get("library") or request.POST.get("library")
    selected_library = (
        _resolve_agronomy_library_entry(_build_agronomy_library_entries(), raw_library)
        if raw_library
        else None
    )
    crop_record_id = payload.get("crop_record_id") or request.POST.get("crop_record_id")
    if not farm_id:
        return JsonResponse({"error": "Debes seleccionar una finca."}, status=400)
    if not prompt:
        return JsonResponse({"error": "Escribe una pregunta para el agronomo."}, status=400)

    farm = get_object_or_404(
        filter_farms_for_user(Farm.objects.all(), request.user, role),
        pk=farm_id,
    )
    crop_record = None
    if crop_record_id:
        crop_record = CropRecord.objects.filter(farm=farm, pk=crop_record_id).first()
    raw_doc_ids = payload.get("document_ids")
    if raw_doc_ids is None:
        document_ids = None
    else:
        document_ids = [int(i) for i in raw_doc_ids if str(i).isdigit()]
    recommendation = build_agronomy_recommendation(
        farm=farm,
        prompt=prompt,
        user=request.user,
        crop_record=crop_record,
        library_name=selected_library["name"] if selected_library else None,
        document_ids=document_ids,
    )
    return JsonResponse({"ok": True, "recommendation": _serialize_agronomy_recommendation(recommendation)})


@login_required
def agronomy_recommendation_detail_api(request, pk: int):
    role = get_user_role(request.user)
    recommendation = get_object_or_404(AgronomyRecommendation, pk=pk)
    if not filter_farms_for_user(Farm.objects.filter(pk=recommendation.farm_id), request.user, role).exists():
        return JsonResponse({"error": "No autorizado"}, status=403)
    return JsonResponse({"ok": True, "recommendation": _serialize_agronomy_recommendation(recommendation)})


@require_POST
@login_required
def agronomy_recommendation_delete(request, pk: int):
    role = get_user_role(request.user)
    if not _can_manage(role):
        return HttpResponseForbidden("No tienes permiso para eliminar recomendaciones.")
    recommendation = get_object_or_404(AgronomyRecommendation, pk=pk)
    if not filter_farms_for_user(Farm.objects.filter(pk=recommendation.farm_id), request.user, role).exists():
        return HttpResponseForbidden("No autorizado para esta finca.")
    crop_record_id = recommendation.crop_record_id
    recommendation.delete()
    next_url = request.POST.get("next") or (
        reverse("plant_detail", args=[crop_record_id]) if crop_record_id else reverse("agronomy_chat")
    )
    return redirect(next_url)


@require_POST
@login_required
def agronomy_confirm_api(request, pk: int):
    role = get_user_role(request.user)
    if not _can_manage(role):
        return JsonResponse({"error": "No autorizado"}, status=403)
    recommendation = get_object_or_404(
        AgronomyRecommendation.objects.select_related("farm"),
        pk=pk,
    )
    if not filter_farms_for_user(Farm.objects.filter(pk=recommendation.farm_id), request.user, role).exists():
        return JsonResponse({"error": "No autorizado para esta finca"}, status=403)

    payload = _parse_json_body(request)
    if payload.get("action") == "dismiss":
        normalized_indexes = []
    else:
        selected_indexes = payload.get("selected_indexes")
        if selected_indexes is not None and not isinstance(selected_indexes, list):
            return JsonResponse({"error": "selected_indexes debe ser una lista"}, status=400)
        try:
            normalized_indexes = (
                [int(index) for index in selected_indexes]
                if selected_indexes is not None
                else None
            )
        except (TypeError, ValueError):
            return JsonResponse({"error": "selected_indexes contiene valores invalidos"}, status=400)
    rec_data = recommendation.recommendation_data or []
    if normalized_indexes is not None:
        out_of_bounds = [i for i in normalized_indexes if i < 0 or i >= len(rec_data)]
        if out_of_bounds:
            return JsonResponse(
                {"error": f"Indices fuera de rango: {out_of_bounds}"}, status=400
            )

    tasks, skipped_titles = apply_agronomy_recommendation(
        recommendation,
        selected_indexes=normalized_indexes,
    )
    return JsonResponse(
        {
            "ok": True,
            "recommendation": _serialize_agronomy_recommendation(recommendation),
            "created_tasks": [
                {
                    "id": task.id,
                    "title": task.title,
                    "scheduled_date": task.scheduled_date.isoformat() if task.scheduled_date else None,
                    "due_date": task.due_date.isoformat() if task.due_date else None,
                }
                for task in tasks
            ],
            "skipped_titles": skipped_titles,
        }
    )


@login_required
def organization_list(request):
    role = get_user_role(request.user)
    if role not in (Role.ADMIN, Role.SUPER_ADMIN):
        return HttpResponseForbidden("No tienes permiso para ver organizaciones.")

    user_orgs = get_user_organizations(request.user)
    if role == Role.SUPER_ADMIN:
        has_orgs = Organization.objects.exists()
    else:
        has_orgs = user_orgs.exists()

    if request.GET.get("required") == "1" and has_orgs:
        return redirect("farm_list")

    organizations = user_orgs
    if role == Role.SUPER_ADMIN:
        organizations = Organization.objects.order_by("name")
    elif user_orgs.exists():
        organizations = user_orgs.order_by("name")
    else:
        organizations = Organization.objects.none()

    can_create = role in (Role.ADMIN, Role.SUPER_ADMIN)

    if request.method == "POST":
        if not can_create:
            return HttpResponseForbidden("No puedes crear mas organizaciones.")
        form = OrganizationForm(request.POST)
        if form.is_valid():
            org = form.save(commit=False)
            org.created_by = request.user
            org.save()
            if role == Role.ADMIN:
                profile = getattr(request.user, "profile", None)
                if profile:
                    profile.organizations.add(org)
            return redirect("farm_list")
    else:
        form = OrganizationForm()

    owner_options = (
        User.objects.order_by("username") if role == Role.SUPER_ADMIN else None
    )

    return render(
        request,
        "fincas/organization_list.html",
        {
            "organizations": organizations,
            "form": form,
            "can_create": can_create,
            "can_delete_orgs": role in (Role.ADMIN, Role.SUPER_ADMIN),
            "owner_options": owner_options,
            "requires_org": request.GET.get("required") == "1" and not has_orgs,
            "title": "Organizaciones",
        },
    )


@login_required
def organization_farms(request, pk: int):
    role = get_user_role(request.user)
    if role != Role.SUPER_ADMIN:
        return HttpResponseForbidden("Solo super admin puede gestionar fincas.")

    organization = get_object_or_404(Organization, pk=pk)
    farms = Farm.objects.select_related("organization").order_by("name")
    assigned_farms = farms.filter(organization=organization)
    available_farms = farms.exclude(organization=organization)

    if request.method == "POST":
        action = (request.POST.get("action") or "").strip()
        farm_id = (request.POST.get("farm_id") or "").strip()
        try:
            farm_id_value = int(farm_id)
        except ValueError:
            farm_id_value = None
        if farm_id_value:
            farm = get_object_or_404(Farm, pk=farm_id_value)
            if action == "add":
                farm.organization = organization
                farm.save(update_fields=["organization"])
            elif action == "remove":
                if farm.organization_id == organization.id:
                    farm.organization = None
                    farm.save(update_fields=["organization"])
        return redirect("organization_farms", pk=organization.pk)

    return render(
        request,
        "fincas/organization_farms.html",
        {
            "organization": organization,
            "available_farms": available_farms,
            "assigned_farms": assigned_farms,
            "title": "Gestionar fincas",
        },
    )


@require_POST
@login_required
def organization_set_owner(request, pk: int):
    """Reasigna el dueño de una organización. Solo el super admin puede hacerlo."""
    role = get_user_role(request.user)
    if role != Role.SUPER_ADMIN:
        return HttpResponseForbidden("Solo super admin puede cambiar el dueño.")
    organization = get_object_or_404(Organization, pk=pk)
    try:
        owner_id = int(request.POST.get("owner_id") or "")
    except ValueError:
        return redirect("organization_list")
    new_owner = get_object_or_404(User, pk=owner_id)
    organization.created_by = new_owner
    organization.save(update_fields=["created_by"])
    # El dueño también debe ser miembro para tener acceso a la organización.
    profile = getattr(new_owner, "profile", None)
    if profile:
        profile.organizations.add(organization)
    return redirect("organization_list")


@require_POST
@login_required
def organization_delete(request, pk: int):
    role = get_user_role(request.user)
    if role not in (Role.ADMIN, Role.SUPER_ADMIN):
        return HttpResponseForbidden("No tienes permiso para eliminar organizaciones.")
    if role == Role.SUPER_ADMIN:
        organization = get_object_or_404(Organization, pk=pk)
    else:
        profile = getattr(request.user, "profile", None)
        if not profile:
            return HttpResponseForbidden("No tienes permiso para eliminar organizaciones.")
        organization = get_object_or_404(Organization.objects.filter(members=profile), pk=pk)
    organization.delete()
    return redirect("organization_list")


@login_required
def user_list(request):
    role = get_user_role(request.user)
    if role not in (Role.ADMIN, Role.SUPER_ADMIN):
        return HttpResponseForbidden("No tienes permiso para gestionar usuarios.")
    users = (
        User.objects.select_related("profile")
        .prefetch_related("profile__organizations")
        .order_by("username")
    )
    if role == Role.ADMIN:
        organizations = get_user_organizations(request.user)
        if organizations.exists():
            users = users.filter(profile__organizations__in=organizations).distinct()
        else:
            users = users.filter(pk=request.user.pk)
    return render(request, "fincas/user_list.html", {"users": users, "title": "Usuarios"})


@login_required
def user_create(request):
    role = get_user_role(request.user)
    if role not in (Role.ADMIN, Role.SUPER_ADMIN):
        return HttpResponseForbidden("No tienes permiso para gestionar usuarios.")
    role_choices = list(Role.choices)
    if role == Role.ADMIN:
        role_choices = [choice for choice in Role.choices if choice[0] != Role.SUPER_ADMIN]
    organizations = (
        Organization.objects.order_by("name")
        if role == Role.SUPER_ADMIN
        else get_user_organizations(request.user)
    )
    if request.method == "POST":
        form = UserCreateForm(
            request.POST,
            request.FILES,
            role_choices=role_choices,
            organization_queryset=organizations,
            show_organizations=True,
        )
        if form.is_valid():
            user = form.save()
            profile = getattr(user, "profile", None)
            selected_orgs = form.cleaned_data.get("organizations")
            if profile:
                if role == Role.ADMIN:
                    profile.organizations.set(selected_orgs if selected_orgs is not None else organizations)
                elif selected_orgs is not None:
                    profile.organizations.set(selected_orgs)
            return redirect("user_list")
    else:
        form = UserCreateForm(
            role_choices=role_choices,
            organization_queryset=organizations,
            show_organizations=True,
        )
    return render(
        request,
        "fincas/user_form.html",
        {"form": form, "title": "Nuevo usuario", "target_profile": None},
    )


@login_required
def user_edit(request, pk: int):
    role = get_user_role(request.user)
    if role not in (Role.ADMIN, Role.SUPER_ADMIN):
        return HttpResponseForbidden("No tienes permiso para gestionar usuarios.")
    if role == Role.ADMIN:
        organizations = get_user_organizations(request.user)
        user = get_object_or_404(
            User.objects.filter(profile__organizations__in=organizations).distinct(), pk=pk
        )
    else:
        user = get_object_or_404(User, pk=pk)
    role_choices = list(Role.choices)
    if role == Role.ADMIN:
        role_choices = [choice for choice in Role.choices if choice[0] != Role.SUPER_ADMIN]
    organizations = (
        Organization.objects.order_by("name")
        if role == Role.SUPER_ADMIN
        else get_user_organizations(request.user)
    )
    if request.method == "POST":
        form = UserEditForm(
            request.POST,
            request.FILES,
            user=user,
            role_choices=role_choices,
            organization_queryset=organizations,
            show_organizations=True,
        )
        if form.is_valid():
            updated = form.save()
            profile = getattr(updated, "profile", None)
            selected_orgs = form.cleaned_data.get("organizations")
            if profile:
                if role == Role.ADMIN:
                    profile.organizations.set(selected_orgs if selected_orgs is not None else organizations)
                elif selected_orgs is not None:
                    profile.organizations.set(selected_orgs)
            return redirect("user_list")
    else:
        form = UserEditForm(
            user=user,
            role_choices=role_choices,
            organization_queryset=organizations,
            show_organizations=True,
        )
    return render(
        request,
        "fincas/user_form.html",
        {"form": form, "title": "Editar usuario", "target_profile": getattr(user, "profile", None)},
    )


@login_required
def user_settings(request):
    profile = getattr(request.user, "profile", None)
    if request.method == "POST":
        form = UserSettingsForm(request.POST, request.FILES, user=request.user)
        if form.is_valid():
            form.save()
            if form.password_changed:
                update_session_auth_hash(request, request.user)
            return redirect("user_settings")
    else:
        form = UserSettingsForm(user=request.user)
    return render(
        request,
        "fincas/user_settings.html",
        {"form": form, "title": "Configuracion de usuario", "profile": profile},
    )


@require_POST
@login_required
def user_delete(request, pk: int):
    role = get_user_role(request.user)
    if role not in (Role.ADMIN, Role.SUPER_ADMIN):
        return HttpResponseForbidden("No tienes permiso para gestionar usuarios.")
    if role == Role.ADMIN:
        organizations = get_user_organizations(request.user)
        user = get_object_or_404(
            User.objects.filter(profile__organizations__in=organizations).distinct(), pk=pk
        )
    else:
        user = get_object_or_404(User, pk=pk)
    if user.pk == request.user.pk:
        return HttpResponseForbidden("No puedes eliminar tu propio usuario.")
    user.delete()
    return redirect("user_list")


@require_POST
@login_required
def farm_delete(request, pk: int):
    role = get_user_role(request.user)
    if not _can_manage(role):
        return HttpResponseForbidden("No tienes permiso para eliminar fincas.")
    farm = get_object_or_404(
        filter_farms_for_user(Farm.objects.all(), request.user, role), pk=pk
    )
    farm.delete()
    return redirect("farm_list")


@require_POST
@login_required
def farm_move(request, pk: int):
    role = get_user_role(request.user)
    if role != Role.SUPER_ADMIN:
        return HttpResponseForbidden("Solo super admin puede mover fincas.")
    farm = get_object_or_404(Farm, pk=pk)
    organization_id = (request.POST.get("organization") or "").strip()
    if organization_id:
        try:
            org_id = int(organization_id)
        except ValueError:
            org_id = None
        if org_id:
            organization = get_object_or_404(Organization, pk=org_id)
            farm.organization = organization
            farm.save(update_fields=["organization"])
    return redirect(request.POST.get("next", "farm_list"))


@login_required
def task_create(request):
    role = get_user_role(request.user)
    if not _can_manage(role):
        return HttpResponseForbidden("No tienes permiso para crear tareas.")
    farm_queryset = filter_farms_for_user(Farm.objects.order_by("name"), request.user, role)
    if request.method == "POST":
        form = TaskQuickCreateForm(request.POST, farm_queryset=farm_queryset)
        if form.is_valid():
            scheduled_dates_raw = (request.POST.get("scheduled_dates") or "").strip()
            scheduled_dates = []
            if scheduled_dates_raw:
                for chunk in scheduled_dates_raw.split(","):
                    value = chunk.strip()
                    if not value:
                        continue
                    try:
                        parsed = date.fromisoformat(value)
                    except ValueError:
                        continue
                    if parsed not in scheduled_dates:
                        scheduled_dates.append(parsed)

            assigned_to_id = (request.POST.get("assigned_to") or "").strip() or None
            assigned_to_user = None
            if assigned_to_id:
                try:
                    assigned_to_user = User.objects.get(pk=int(assigned_to_id))
                except (User.DoesNotExist, ValueError):
                    assigned_to_user = None

            if scheduled_dates:
                for scheduled_date in scheduled_dates:
                    task = Task(
                        title=form.cleaned_data["title"],
                        farm=form.cleaned_data["farm"],
                        due_date=form.cleaned_data["due_date"],
                        scheduled_date=scheduled_date,
                        assigned_to=assigned_to_user,
                    )
                    task.save()
            else:
                task = Task(
                    title=form.cleaned_data["title"],
                    farm=form.cleaned_data["farm"],
                    due_date=form.cleaned_data["due_date"],
                    assigned_to=assigned_to_user,
                )
                scheduled_value = (request.POST.get("scheduled_date") or "").strip()
                if scheduled_value:
                    try:
                        task.scheduled_date = date.fromisoformat(scheduled_value)
                    except ValueError:
                        pass
                task.save()
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"ok": True})
            return redirect(request.POST.get("next", "task_week"))
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"errors": form.errors.get_json_data()}, status=400)
    else:
        initial = {}
        farm_id_param = request.GET.get("farm_id")
        if farm_id_param:
            try:
                farm_id = int(farm_id_param)
            except ValueError:
                farm_id = None
            if farm_id:
                initial["farm"] = farm_queryset.filter(pk=farm_id).first()
        due_date_param = request.GET.get("due_date")
        if due_date_param:
            try:
                initial["due_date"] = date.fromisoformat(due_date_param)
            except ValueError:
                pass
        form = TaskQuickCreateForm(initial=initial, farm_queryset=farm_queryset)

    scheduled_date = ""
    scheduled_param = (request.GET.get("scheduled_date") or "").strip()
    if scheduled_param:
        try:
            date.fromisoformat(scheduled_param)
        except ValueError:
            scheduled_date = ""
        else:
            scheduled_date = scheduled_param

    return render(
        request,
        "fincas/task_create.html",
        {
            "form": form,
            "scheduled_date": scheduled_date,
            "title": "Nueva tarea",
        },
    )


@login_required
def task_edit(request, pk: int):
    role = get_user_role(request.user)
    if not _can_manage(role):
        return HttpResponseForbidden("No tienes permiso para editar tareas.")
    task = get_object_or_404(
        filter_tasks_for_user(Task.objects.select_related("farm"), request.user, role), pk=pk
    )
    farm_queryset = filter_farms_for_user(Farm.objects.order_by("name"), request.user, role)
    assignee_queryset = _farm_org_user_queryset(task.farm) if task.farm_id else User.objects.none()
    if task.assigned_to_id:
        assignee_queryset = (
            User.objects.filter(Q(pk__in=assignee_queryset.values("pk")) | Q(pk=task.assigned_to_id))
            .distinct()
            .order_by("first_name", "username")
        )
    if request.method == "POST":
        form = TaskForm(
            request.POST, instance=task, allow_status=True,
            farm_queryset=farm_queryset, assignee_queryset=assignee_queryset,
        )
        if form.is_valid():
            form.save()
            return redirect("task_week")
    else:
        form = TaskForm(
            instance=task, allow_status=True,
            farm_queryset=farm_queryset, assignee_queryset=assignee_queryset,
        )
    return render(request, "fincas/task_form.html", {"form": form, "title": "Editar tarea"})


@login_required
def task_week(request):
    role = get_user_role(request.user)
    try:
        week_offset = int(request.GET.get("week", "0"))
    except ValueError:
        week_offset = 0
    today = timezone.localdate()
    start = today - timedelta(days=today.weekday()) + timedelta(weeks=week_offset)
    end = start + timedelta(days=6)

    tasks = Task.objects.select_related("status", "assigned_to", "farm").filter(
        scheduled_date__range=(start, end)
    )
    tasks = filter_tasks_for_user(tasks, request.user, role)
    if role not in (Role.ADMIN, Role.PEON_ADMIN, Role.SUPER_ADMIN):
        tasks = tasks.filter(assigned_to=request.user)

    weekday_labels = ["Lunes", "Martes", "Miercoles", "Jueves", "Viernes", "Sabado", "Domingo"]
    days = []
    tasks_by_day: dict = {}
    for index in range(7):
        day = start + timedelta(days=index)
        tasks_by_day[day] = []
        days.append(
            {
                "date": day,
                "label": weekday_labels[day.weekday()],
                "tasks": tasks_by_day[day],
                "is_today": day == today,
            }
        )

    for task in tasks:
        if task.scheduled_date in tasks_by_day:
            tasks_by_day[task.scheduled_date].append(task)

    no_date_tasks = []
    if role in (Role.ADMIN, Role.PEON_ADMIN, Role.SUPER_ADMIN):
        no_date_tasks = filter_tasks_for_user(
            Task.objects.select_related("status", "assigned_to", "farm").filter(
                scheduled_date__isnull=True
            ),
            request.user,
            role,
        )

    is_my_week = role not in (Role.ADMIN, Role.PEON_ADMIN, Role.SUPER_ADMIN)

    return render(
        request,
        "fincas/task_week.html",
        {
            "days": days,
            "week_offset": week_offset,
            "start": start,
            "end": end,
            "no_date_tasks": no_date_tasks,
            "is_my_week": is_my_week,
            "title": "Pendientes",
            "active_tab": "week",
        },
    )


@login_required
def task_month(request):
    role = get_user_role(request.user)
    try:
        month_offset = int(request.GET.get("month", "0"))
    except ValueError:
        month_offset = 0

    today = timezone.localdate()
    month_index = today.month - 1 + month_offset
    year = today.year + (month_index // 12)
    month = month_index % 12 + 1
    month_start = date(year, month, 1)

    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)
    month_end = next_month - timedelta(days=1)

    grid_start = month_start - timedelta(days=month_start.weekday())
    grid_end = month_end + timedelta(days=(6 - month_end.weekday()))

    tasks = Task.objects.select_related("status", "assigned_to", "farm").filter(
        scheduled_date__range=(grid_start, grid_end)
    )
    tasks = filter_tasks_for_user(tasks, request.user, role)
    if role not in (Role.ADMIN, Role.PEON_ADMIN, Role.SUPER_ADMIN):
        tasks = tasks.filter(assigned_to=request.user)

    tasks_by_day: dict = {}
    current = grid_start
    while current <= grid_end:
        tasks_by_day[current] = []
        current += timedelta(days=1)

    for task in tasks:
        if task.scheduled_date in tasks_by_day:
            tasks_by_day[task.scheduled_date].append(task)

    weeks = []
    month_days = []
    month_task_total = 0
    current = grid_start
    while current <= grid_end:
        week = []
        for _ in range(7):
            day_tasks = tasks_by_day.get(current, [])
            in_month = current.month == month
            day_data = {
                "date": current,
                "tasks": day_tasks,
                "task_count": len(day_tasks),
                "in_month": in_month,
                "is_today": current == today,
            }
            week.append(
                day_data
            )
            if in_month:
                month_days.append(day_data)
                month_task_total += len(day_tasks)
            current += timedelta(days=1)
        weeks.append(week)

    weekday_labels = ["Lunes", "Martes", "Miercoles", "Jueves", "Viernes", "Sabado", "Domingo"]
    return render(
        request,
        "fincas/task_month.html",
        {
            "weeks": weeks,
            "weekday_labels": weekday_labels,
            "month_start": month_start,
            "month_end": month_end,
            "month_offset": month_offset,
            "month_days": month_days,
            "month_task_total": month_task_total,
            "today": today,
            "title": "Pendientes",
            "active_tab": "month",
        },
    )


@login_required
def task_list(request):
    role = get_user_role(request.user)
    tasks = Task.objects.select_related("status", "assigned_to", "farm").order_by(
        "-created_at"
    )
    tasks = filter_tasks_for_user(tasks, request.user, role)
    if role not in (Role.ADMIN, Role.PEON_ADMIN, Role.SUPER_ADMIN):
        tasks = tasks.filter(assigned_to=request.user)
    return render(
        request,
        "fincas/task_list.html",
        {
            "tasks": tasks,
            "title": "Pendientes",
            "active_tab": "list",
        },
    )


@login_required
def my_week(request):
    role = get_user_role(request.user)
    base_url = reverse("my_week")
    chart_reports = filter_reports_for_user(HarvestReport.objects.all(), request.user, role)
    if role not in (Role.ADMIN, Role.PEON_ADMIN, Role.SUPER_ADMIN):
        chart_reports = chart_reports.filter(created_by=request.user)

    chart_points = []
    for row in (
        chart_reports.values("report_date")
        .annotate(total=Sum("quantity"))
        .order_by("report_date")
    ):
        report_date = row["report_date"]
        total = row["total"] or 0
        chart_points.append(
            {
                "date": report_date.isoformat(),
                "label": report_date.strftime("%d/%m"),
                "total": float(total),
            }
        )

    farm_queryset = filter_farms_for_user(Farm.objects.order_by("name"), request.user, role)
    farms_geo = list(
        farm_queryset.exclude(latitude__isnull=True, longitude__isnull=True).values(
            "id",
            "name",
            "latitude",
            "longitude",
        )
    )

    form = None
    selected_farm = None
    report_date_value = timezone.localdate()
    started = True

    if True:
        raw_farm_id = request.POST.get("farm") if request.method == "POST" else request.GET.get("farm")
        if raw_farm_id:
            try:
                selected_farm = farm_queryset.filter(pk=int(raw_farm_id)).first()
            except (TypeError, ValueError):
                selected_farm = None

        raw_report_date = request.POST.get("report_date") if request.method == "POST" else request.GET.get("report_date")
        if raw_report_date:
            try:
                report_date_value = date.fromisoformat(raw_report_date)
            except ValueError:
                report_date_value = timezone.localdate()

        harvester_queryset = (
            _farm_org_user_queryset(selected_farm)
            if selected_farm
            else User.objects.none()
        )

        if request.method == "POST":
            form = HarvestRegisterForm(
                request.POST,
                farm_queryset=farm_queryset,
                harvester_queryset=harvester_queryset,
            )
            started = True
            if form.is_valid():
                selected_farm = form.cleaned_data["farm"]
                report_date_value = form.cleaned_data["report_date"]
                chosen_harvester = form.cleaned_data.get("harvester")
                report = HarvestReport.objects.create(
                    farm=selected_farm,
                    report_date=report_date_value,
                    quantity=form.total_quantity,
                    unit="cajuelas",
                    created_by=chosen_harvester or request.user,
                )
                query = urlencode(
                    {
                        "done": "1",
                        "farm": selected_farm.id,
                        "report_date": report_date_value.isoformat(),
                        "report": report.id,
                    }
                )
                return redirect(f"{base_url}?{query}")
        elif started:
            form = HarvestRegisterForm(
                initial={
                    "report_date": report_date_value,
                    "farm": selected_farm,
                    "quantity": 0,
                    "quarter_cajuelas": Decimal("0"),
                },
                farm_queryset=farm_queryset,
                harvester_queryset=harvester_queryset,
            )

    day_reports = []
    day_total = Decimal("0")
    if selected_farm:
        day_reports = list(
            HarvestReport.objects.select_related("farm", "created_by")
            .filter(farm=selected_farm, report_date=report_date_value)
            .order_by("-created_at", "-id")[:5]
        )
        for report in day_reports:
            day_total += report.quantity or Decimal("0")

    farm_harvesters = []
    if selected_farm:
        farm_harvesters = list(_farm_org_user_queryset(selected_farm))

    quickreg_qr_url = ""
    if selected_farm:
        active_token = (
            selected_farm.quick_register_tokens.filter(is_active=True)
            .order_by("-created_at")
            .first()
        )
        if active_token is None and _can_manage(role):
            active_token = FarmQuickRegisterToken.objects.create(
                farm=selected_farm, created_by=request.user
            )
        if active_token is not None:
            quickreg_qr_url = request.build_absolute_uri(
                reverse("quickreg_form", args=[str(active_token.token)])
            )

    receiver_invoice = None
    receiver_invoice_form = None
    receiver_diff = None
    if selected_farm:
        receiver_invoice = (
            HarvestReceiverInvoice.objects
            .filter(farm=selected_farm, report_date=report_date_value)
            .first()
        )
        receiver_invoice_form = HarvestReceiverInvoiceForm(instance=receiver_invoice)
        if receiver_invoice is not None and day_total:
            receiver_diff = (receiver_invoice.quantity_received or Decimal("0")) - day_total

    return render(
        request,
        "fincas/harvest_dashboard.html",
        {
            "title": "Cosechas",
            "register_started": started,
            "register_done": request.GET.get("done") == "1",
            "form": form,
            "selected_farm": selected_farm,
            "report_date_value": report_date_value,
            "farms_geo": farms_geo,
            "day_reports": day_reports,
            "day_total": day_total,
            "chart_points": chart_points,
            "farm_harvesters": farm_harvesters,
            "receiver_invoice": receiver_invoice,
            "receiver_invoice_form": receiver_invoice_form,
            "receiver_diff": receiver_diff,
            "quickreg_qr_url": quickreg_qr_url,
        },
    )


@login_required
@require_POST
def harvest_receiver_invoice_upload(request):
    role = get_user_role(request.user)
    farm_queryset = filter_farms_for_user(Farm.objects.all(), request.user, role)
    raw_farm_id = request.POST.get("farm")
    raw_report_date = request.POST.get("report_date")
    try:
        farm = farm_queryset.get(pk=int(raw_farm_id)) if raw_farm_id else None
    except (ValueError, Farm.DoesNotExist):
        farm = None
    try:
        report_date_value = (
            date.fromisoformat(raw_report_date) if raw_report_date else timezone.localdate()
        )
    except ValueError:
        report_date_value = timezone.localdate()
    if farm is None:
        return HttpResponseForbidden("Finca no valida.")

    instance = HarvestReceiverInvoice.objects.filter(
        farm=farm, report_date=report_date_value
    ).first()
    form = HarvestReceiverInvoiceForm(request.POST, request.FILES, instance=instance)
    base_url = reverse("my_week")
    query = urlencode({"farm": farm.id, "report_date": report_date_value.isoformat()})
    if not form.is_valid():
        return redirect(f"{base_url}?{query}&invoice_error=1")
    invoice = form.save(commit=False)
    invoice.farm = farm
    invoice.report_date = report_date_value
    if invoice.uploaded_by_id is None:
        invoice.uploaded_by = request.user
    invoice.save()
    return redirect(f"{base_url}?{query}&invoice_saved=1")


@login_required
def status_manage(request):
    role = get_user_role(request.user)
    if role not in (Role.ADMIN, Role.SUPER_ADMIN):
        return HttpResponseForbidden("Solo admin puede gestionar estados.")
    statuses = TaskStatus.objects.all().order_by("order", "id")
    if request.method == "POST":
        form = TaskStatusForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect("status_manage")
    else:
        form = TaskStatusForm()
    return render(
        request,
        "fincas/status_form.html",
        {"form": form, "statuses": statuses, "title": "Estados de tareas"},
    )


@require_POST
@login_required
def farm_refresh(request, pk: int):
    role = get_user_role(request.user)
    if not _can_manage(role):
        return HttpResponseForbidden("No tienes permiso para actualizar fincas.")
    farm = get_object_or_404(
        filter_farms_for_user(Farm.objects.all(), request.user, role), pk=pk
    )
    update_farm_geodata(farm)
    return redirect("farm_list")


@require_POST
@login_required
def task_move(request, pk: int):
    role = get_user_role(request.user)
    if not _can_move_tasks(role):
        return JsonResponse({"error": "No autorizado"}, status=403)
    task = get_object_or_404(
        filter_tasks_for_user(Task.objects.select_related("farm"), request.user, role), pk=pk
    )
    if role == Role.COSECHADOR and task.assigned_to_id != request.user.id:
        return JsonResponse({"error": "Solo puedes mover tus tareas"}, status=403)

    status_id = request.POST.get("status_id")
    if status_id:
        status = get_object_or_404(TaskStatus, pk=status_id)
        task.status = status
    else:
        task.status = None
    task.save()
    return JsonResponse({"ok": True})


@require_POST
@login_required
def task_schedule(request, pk: int):
    role = get_user_role(request.user)
    if not _can_move_tasks(role):
        return JsonResponse({"error": "No autorizado"}, status=403)
    task = get_object_or_404(
        filter_tasks_for_user(Task.objects.select_related("farm"), request.user, role), pk=pk
    )
    if role == Role.COSECHADOR and task.assigned_to_id != request.user.id:
        return JsonResponse({"error": "Solo puedes mover tus tareas"}, status=403)

    scheduled_date = (request.POST.get("scheduled_date") or "").strip()
    if not scheduled_date:
        task.scheduled_date = None
        task.save(update_fields=["scheduled_date"])
        return JsonResponse({"ok": True, "scheduled_date": None})

    try:
        parsed_date = date.fromisoformat(scheduled_date)
    except ValueError:
        return JsonResponse({"error": "Fecha invalida"}, status=400)

    task.scheduled_date = parsed_date
    task.save(update_fields=["scheduled_date"])
    return JsonResponse({"ok": True, "scheduled_date": parsed_date.isoformat()})


@login_required
def task_comments(request, pk: int):
    role = get_user_role(request.user)
    task = get_object_or_404(
        filter_tasks_for_user(Task.objects.select_related("farm"), request.user, role), pk=pk
    )
    comments = task.comments.select_related("author").order_by("created_at", "id")
    data = []
    for comment in comments:
        author = comment.author.username if comment.author else "-"
        created_at = timezone.localtime(comment.created_at).strftime("%d/%m/%Y %H:%M")
        data.append(
            {
                "id": comment.id,
                "author": author,
                "body": comment.body,
                "created_at": created_at,
                "attachment_url": comment.attachment.url if comment.attachment else "",
                "attachment_name": (
                    comment.attachment.name.split("/")[-1] if comment.attachment else ""
                ),
            }
        )
    return JsonResponse({"comments": data})


@require_POST
@login_required
def task_comment_create(request, pk: int):
    role = get_user_role(request.user)
    task = get_object_or_404(
        filter_tasks_for_user(Task.objects.select_related("farm"), request.user, role), pk=pk
    )
    body = (request.POST.get("body") or "").strip()
    if not body:
        return JsonResponse({"error": "Comentario vacio."}, status=400)
    attachment = request.FILES.get("attachment")
    comment = TaskComment.objects.create(
        task=task, author=request.user, body=body, attachment=attachment
    )
    created_at = timezone.localtime(comment.created_at).strftime("%d/%m/%Y %H:%M")
    return JsonResponse(
        {
            "comment": {
                "id": comment.id,
                "author": comment.author.username if comment.author else "-",
                "body": comment.body,
                "created_at": created_at,
                "attachment_url": comment.attachment.url if comment.attachment else "",
                "attachment_name": (
                    comment.attachment.name.split("/")[-1] if comment.attachment else ""
                ),
            }
        }
    )


@require_POST
@login_required
def task_complete(request, pk: int):
    role = get_user_role(request.user)
    if not _can_move_tasks(role):
        return JsonResponse({"error": "No autorizado"}, status=403)
    task = get_object_or_404(
        filter_tasks_for_user(Task.objects.select_related("farm"), request.user, role), pk=pk
    )
    if role == Role.COSECHADOR and task.assigned_to_id != request.user.id:
        return JsonResponse({"error": "Solo puedes completar tus tareas"}, status=403)

    comment_text = (request.POST.get("comment") or "").strip()
    if not comment_text:
        comment_text = "El usuario a cerrado esto."

    status = TaskStatus.objects.filter(name__iexact="Listo").first()
    if not status:
        next_order = TaskStatus.objects.aggregate(max_order=Max("order")).get("max_order") or 0
        status = TaskStatus.objects.create(name="Listo", order=next_order + 1, color="#2f4a3a")

    task.status = status
    task.save(update_fields=["status"])
    TaskComment.objects.create(task=task, author=request.user, body=comment_text)

    return JsonResponse({"ok": True})


@login_required
def task_assign_api(request, pk: int):
    """GET: usuarios asignables + asignado actual. POST: asigna sin entrar a editar."""
    role = get_user_role(request.user)
    task = get_object_or_404(
        filter_tasks_for_user(
            Task.objects.select_related("farm", "assigned_to"), request.user, role
        ),
        pk=pk,
    )
    can_assign = _can_manage(role)
    if task.farm_id:
        base_qs = _farm_org_user_queryset(task.farm)
    else:
        base_qs = User.objects.none()
    user_ids = set(base_qs.values_list("pk", flat=True))
    if task.assigned_to_id:
        user_ids.add(task.assigned_to_id)
    users = User.objects.filter(pk__in=user_ids).order_by("username")

    if request.method == "GET":
        return JsonResponse({
            "ok": True,
            "can_assign": can_assign,
            "current_id": task.assigned_to_id,
            "users": [
                {"id": u.id, "label": u.get_full_name() or u.username} for u in users
            ],
        })

    if request.method != "POST":
        return JsonResponse({"error": "Método no permitido"}, status=405)
    if not can_assign:
        return JsonResponse({"error": "No autorizado"}, status=403)

    raw = (request.POST.get("assigned_to") or "").strip()
    if raw == "":
        task.assigned_to = None
    else:
        try:
            uid = int(raw)
        except ValueError:
            return JsonResponse({"error": "Usuario inválido"}, status=400)
        if uid not in user_ids:
            return JsonResponse({"error": "Ese usuario no es asignable a esta tarea"}, status=400)
        task.assigned_to_id = uid
    task.save(update_fields=["assigned_to"])
    label = (
        (task.assigned_to.get_full_name() or task.assigned_to.username)
        if task.assigned_to_id
        else "-"
    )
    return JsonResponse({"ok": True, "assigned_id": task.assigned_to_id, "assigned_label": label})


@require_POST
@login_required
def task_delete(request, pk: int):
    role = get_user_role(request.user)
    is_ajax = request.headers.get("x-requested-with") == "XMLHttpRequest"
    if not _can_manage(role):
        if is_ajax:
            return JsonResponse({"error": "No tienes permiso para eliminar tareas."}, status=403)
        return HttpResponseForbidden("No tienes permiso para eliminar tareas.")
    task = get_object_or_404(
        filter_tasks_for_user(Task.objects.select_related("farm"), request.user, role), pk=pk
    )
    task.delete()
    if is_ajax:
        return JsonResponse({"ok": True, "id": pk})
    return redirect(request.POST.get("next", "task_week"))


# ---------------------------------------------------------------------------
# Aerial map (drone video) endpoints
# ---------------------------------------------------------------------------


_AERIAL_VIDEO_TYPES = {
    "video/mp4",
    "video/quicktime",
    "video/x-msvideo",
    "video/x-matroska",
    "video/webm",
}


def _aerial_video_max_bytes() -> int:
    return int(getattr(settings, "AERIAL_VIDEO_MAX_BYTES", 250 * 1024 * 1024))


def _aerial_upload_max_bytes() -> int:
    return int(getattr(settings, "AERIAL_UPLOAD_MAX_BYTES", 100 * 1024 * 1024))


def _aerial_upload_chunk_bytes() -> int:
    configured = int(getattr(settings, "AERIAL_UPLOAD_CHUNK_BYTES", 24 * 1024 * 1024))
    return max(1, min(configured, _aerial_upload_max_bytes()))


def _aerial_chunk_session_stale_seconds() -> int:
    return int(getattr(settings, "AERIAL_UPLOAD_SESSION_STALE_SECONDS", 12 * 60 * 60))


def _aerial_upload_sessions_root() -> Path:
    root = Path(settings.MEDIA_ROOT) / "_aerial_uploads"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _aerial_upload_session_dir(upload_id: str) -> Path:
    return _aerial_upload_sessions_root() / upload_id


def _aerial_upload_meta_path(upload_id: str) -> Path:
    return _aerial_upload_session_dir(upload_id) / "meta.json"


def _normalize_aerial_upload_id(value: str | None) -> str:
    try:
        return uuid.UUID(str(value or "").strip()).hex
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("ID de subida inválido.") from exc


def _load_aerial_upload_meta(upload_id: str) -> dict:
    meta_path = _aerial_upload_meta_path(upload_id)
    if not meta_path.exists():
        raise FileNotFoundError("No encontré la sesión de subida.")
    return json.loads(meta_path.read_text(encoding="utf-8"))


def _save_aerial_upload_meta(upload_id: str, payload: dict) -> None:
    session_dir = _aerial_upload_session_dir(upload_id)
    session_dir.mkdir(parents=True, exist_ok=True)
    _aerial_upload_meta_path(upload_id).write_text(
        json.dumps(payload, ensure_ascii=False),
        encoding="utf-8",
    )


def _cleanup_stale_aerial_upload_sessions() -> None:
    stale_seconds = _aerial_chunk_session_stale_seconds()
    if stale_seconds <= 0:
        return
    stale_before = timezone.now() - timedelta(seconds=stale_seconds)
    for session_dir in _aerial_upload_sessions_root().iterdir():
        if not session_dir.is_dir():
            continue
        meta_path = session_dir / "meta.json"
        try:
            if meta_path.exists():
                payload = json.loads(meta_path.read_text(encoding="utf-8"))
                updated_at = payload.get("updated_at") or payload.get("created_at")
                updated_dt = datetime.fromisoformat(updated_at)
                if timezone.is_naive(updated_dt):
                    updated_dt = timezone.make_aware(updated_dt, dt_timezone.utc)
            else:
                updated_dt = timezone.make_aware(
                    datetime.fromtimestamp(session_dir.stat().st_mtime),
                    dt_timezone.utc,
                )
        except Exception:
            updated_dt = timezone.make_aware(
                datetime.fromtimestamp(session_dir.stat().st_mtime),
                dt_timezone.utc,
            )
        if updated_dt < stale_before:
            shutil.rmtree(session_dir, ignore_errors=True)


def _create_aerial_map_record(farm: Farm, video_file, user) -> FarmAerialMap:
    aerial = FarmAerialMap.objects.create(
        farm=farm,
        video=video_file,
        status=FarmAerialMap.Status.PROCESSING,
        processing_progress=4,
        processing_stage="En cola en el servidor",
        processing_log=[
            {
                "at": timezone.now().isoformat(),
                "message": "Video recibido. Esperando turno para procesarlo en el servidor.",
            }
        ],
        created_by=user,
    )
    dispatch_aerial_processing(aerial.id)
    return aerial


def _normalize_aerial_bounds(bounds) -> list[list[float]]:
    if not isinstance(bounds, list) or len(bounds) != 2:
        raise ValueError("bounds must have two corners")
    normalized = [
        [float(bounds[0][0]), float(bounds[0][1])],
        [float(bounds[1][0]), float(bounds[1][1])],
    ]
    if not all(math.isfinite(coord) for point in normalized for coord in point):
        raise ValueError("bounds must be finite numbers")
    return normalized


def _normalize_aerial_rotation(value) -> float:
    try:
        rotation = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(rotation):
        return 0.0
    return rotation % 360


def _normalize_aerial_anchors(anchors) -> list[list[float]]:
    if not isinstance(anchors, list) or len(anchors) != 3:
        raise ValueError("anchors must have three points")
    normalized = []
    for point in anchors:
        if not isinstance(point, list) or len(point) < 2:
            raise ValueError("anchor point must be [lat, lng]")
        lat = float(point[0])
        lng = float(point[1])
        if not math.isfinite(lat) or not math.isfinite(lng):
            raise ValueError("anchor point must be finite")
        normalized.append([lat, lng])
    return normalized


def _aerial_placement_from_storage(
    value,
) -> tuple[list[list[float]] | None, float, list[list[float]] | None]:
    if isinstance(value, dict):
        raw_bounds = value.get("bounds")
        raw_rotation = value.get("rotation")
        raw_anchors = value.get("anchors")
    else:
        raw_bounds = value
        raw_rotation = 0
        raw_anchors = None
    try:
        bounds = _normalize_aerial_bounds(raw_bounds)
    except (TypeError, ValueError, IndexError):
        bounds = None
    try:
        anchors = _normalize_aerial_anchors(raw_anchors)
    except (TypeError, ValueError, IndexError):
        anchors = None
    return bounds, _normalize_aerial_rotation(raw_rotation), anchors


def _serialize_aerial(aerial: FarmAerialMap | None) -> dict:
    if aerial is None:
        return {"exists": False}
    bounds, rotation, anchors = _aerial_placement_from_storage(aerial.bounds_json)
    image_url = ""
    if aerial.image:
        image_url = (
            reverse("farm_aerial_image", args=[aerial.farm_id, aerial.id])
            + f"?v={int(aerial.updated_at.timestamp())}"
        )
    return {
        "exists": True,
        "id": aerial.id,
        "status": aerial.status,
        "error": aerial.error,
        "progress": aerial.processing_progress,
        "stage": aerial.processing_stage,
        "log": aerial.processing_log or [],
        "image_url": image_url,
        "bounds": bounds,
        "rotation": rotation,
        "anchors": anchors,
        "frame_count": aerial.frame_count,
        "created_at": aerial.created_at.isoformat(),
        "updated_at": aerial.updated_at.isoformat(),
    }


def _refresh_stale_aerial(aerial: FarmAerialMap | None) -> FarmAerialMap | None:
    if aerial is None:
        return None
    if aerial.status not in (
        FarmAerialMap.Status.PENDING,
        FarmAerialMap.Status.PROCESSING,
    ):
        return aerial

    stale_after_seconds = getattr(
        settings,
        "AERIAL_PROCESSING_STALE_SECONDS",
        20 * 60,
    )
    if stale_after_seconds <= 0:
        return aerial

    stale_before = timezone.now() - timedelta(seconds=stale_after_seconds)
    if aerial.updated_at >= stale_before:
        return aerial

    aerial.set_processing_state(
        status=FarmAerialMap.Status.FAILED,
        progress=max(aerial.processing_progress, 1),
        stage="Procesamiento interrumpido",
        message=(
            "El procesamiento anterior quedó incompleto y se marcó como fallido "
            "por tiempo de espera."
        ),
        error=(
            "El procesamiento anterior quedó incompleto. "
            "Probá subiendo el video de nuevo."
        ),
    )
    return aerial


def _get_editable_farm(request, pk: int) -> Farm:
    role = get_user_role(request.user)
    if not _can_manage(role):
        raise PermissionError
    organizations = get_user_organizations(request.user)
    return get_object_or_404(
        filter_farms_for_user(
            Farm.objects.all(), request.user, role, organizations=organizations
        ),
        pk=pk,
    )


@require_POST
@login_required
def aerial_upload(request, pk: int):
    try:
        farm = _get_editable_farm(request, pk)
    except PermissionError:
        return HttpResponseForbidden("No tienes permiso para esta finca.")

    max_bytes = _aerial_upload_max_bytes()
    max_mb = max_bytes // (1024 * 1024)
    try:
        video = request.FILES.get("video")
    except RequestDataTooBig:
        return JsonResponse(
            {
                "error": (
                    "El video excede el tamaño permitido por el servidor. "
                    f"Probá con uno menor a {max_mb} MB."
                )
            },
            status=400,
        )

    if video is None:
        return JsonResponse({"error": "Debes adjuntar un video."}, status=400)

    if video.size and video.size > max_bytes:
        return JsonResponse(
            {
                "error": (
                    f"El video pesa {video.size // (1024 * 1024)} MB; el máximo es "
                    f"{max_mb} MB."
                )
            },
            status=400,
        )
    content_type = (video.content_type or "").lower()
    if content_type and content_type not in _AERIAL_VIDEO_TYPES:
        return JsonResponse(
            {"error": f"Formato no soportado ({content_type}). Subí mp4, mov, mkv o webm."},
            status=400,
        )

    aerial = _create_aerial_map_record(farm, video, request.user)
    return JsonResponse(_serialize_aerial(aerial))


@require_POST
@login_required
def aerial_upload_init(request, pk: int):
    try:
        farm = _get_editable_farm(request, pk)
    except PermissionError:
        return HttpResponseForbidden("No tienes permiso para esta finca.")

    _cleanup_stale_aerial_upload_sessions()
    payload = _parse_json_body(request)
    file_name = (payload.get("name") or "").strip() or "video.mp4"
    content_type = (payload.get("content_type") or "").strip().lower()
    try:
        total_size = int(payload.get("size") or 0)
    except (TypeError, ValueError):
        total_size = 0

    max_bytes = _aerial_video_max_bytes()
    max_mb = max_bytes // (1024 * 1024)
    if total_size <= 0:
        return JsonResponse({"error": "El video está vacío o no indicó tamaño."}, status=400)
    if total_size > max_bytes:
        return JsonResponse(
            {
                "error": (
                    f"El video pesa {total_size // (1024 * 1024)} MB; el máximo total es "
                    f"{max_mb} MB."
                )
            },
            status=400,
        )
    if content_type and content_type not in _AERIAL_VIDEO_TYPES:
        return JsonResponse(
            {"error": f"Formato no soportado ({content_type}). Subí mp4, mov, mkv o webm."},
            status=400,
        )

    upload_id = uuid.uuid4().hex
    now_iso = timezone.now().isoformat()
    _save_aerial_upload_meta(
        upload_id,
        {
            "upload_id": upload_id,
            "farm_id": farm.id,
            "user_id": request.user.id,
            "name": file_name,
            "content_type": content_type,
            "size": total_size,
            "chunk_size": _aerial_upload_chunk_bytes(),
            "created_at": now_iso,
            "updated_at": now_iso,
        },
    )
    return JsonResponse(
        {
            "ok": True,
            "upload_id": upload_id,
            "chunk_size": _aerial_upload_chunk_bytes(),
            "max_bytes": max_bytes,
        }
    )


@require_POST
@login_required
def aerial_upload_chunk(request, pk: int):
    try:
        farm = _get_editable_farm(request, pk)
    except PermissionError:
        return HttpResponseForbidden("No tienes permiso para esta finca.")

    chunk_bytes = _aerial_upload_chunk_bytes()
    chunk_mb = chunk_bytes // (1024 * 1024)
    try:
        upload = request.FILES.get("chunk")
    except RequestDataTooBig:
        return JsonResponse(
            {
                "error": (
                    "Una parte del video excede el tamaño permitido por el servidor. "
                    f"Probá con bloques menores a {chunk_mb} MB."
                )
            },
            status=400,
        )

    if upload is None:
        return JsonResponse({"error": "Falta una parte del video."}, status=400)
    try:
        upload_id = _normalize_aerial_upload_id(request.POST.get("upload_id"))
        chunk_index = int(request.POST.get("chunk_index") or -1)
        total_chunks = int(request.POST.get("total_chunks") or 0)
        total_size = int(request.POST.get("total_size") or 0)
    except (ValueError, TypeError):
        return JsonResponse({"error": "Metadatos de subida inválidos."}, status=400)

    if total_chunks <= 0 or chunk_index < 0 or chunk_index >= total_chunks:
        return JsonResponse({"error": "La parte enviada es inválida."}, status=400)
    if upload.size and upload.size > chunk_bytes:
        return JsonResponse(
            {"error": f"Cada parte debe pesar menos de {chunk_mb} MB."},
            status=400,
        )
    try:
        meta = _load_aerial_upload_meta(upload_id)
    except (FileNotFoundError, json.JSONDecodeError):
        return JsonResponse({"error": "No encontré la sesión de subida."}, status=400)

    if meta.get("farm_id") != farm.id or meta.get("user_id") != request.user.id:
        return JsonResponse({"error": "La sesión de subida no coincide."}, status=400)
    if total_size != int(meta.get("size") or 0):
        return JsonResponse({"error": "El tamaño total del video no coincide."}, status=400)

    meta["total_chunks"] = total_chunks
    meta["updated_at"] = timezone.now().isoformat()
    _save_aerial_upload_meta(upload_id, meta)

    session_dir = _aerial_upload_session_dir(upload_id)
    session_dir.mkdir(parents=True, exist_ok=True)
    part_path = session_dir / f"{chunk_index:06d}.part"
    with part_path.open("wb") as fh:
        for chunk in upload.chunks():
            fh.write(chunk)

    return JsonResponse(
        {
            "ok": True,
            "upload_id": upload_id,
            "chunk_index": chunk_index,
            "total_chunks": total_chunks,
        }
    )


@require_POST
@login_required
def aerial_upload_complete(request, pk: int):
    try:
        farm = _get_editable_farm(request, pk)
    except PermissionError:
        return HttpResponseForbidden("No tienes permiso para esta finca.")

    payload = _parse_json_body(request)
    try:
        upload_id = _normalize_aerial_upload_id(payload.get("upload_id"))
        total_chunks = int(payload.get("total_chunks") or 0)
        total_size = int(payload.get("total_size") or 0)
    except (ValueError, TypeError):
        return JsonResponse({"error": "No pude completar la subida."}, status=400)

    try:
        meta = _load_aerial_upload_meta(upload_id)
    except (FileNotFoundError, json.JSONDecodeError):
        return JsonResponse({"error": "No encontré la sesión de subida."}, status=400)

    session_dir = _aerial_upload_session_dir(upload_id)
    if meta.get("farm_id") != farm.id or meta.get("user_id") != request.user.id:
        return JsonResponse({"error": "La sesión de subida no coincide."}, status=400)
    if total_size != int(meta.get("size") or 0):
        return JsonResponse({"error": "El tamaño total del video no coincide."}, status=400)
    expected_chunks = int(meta.get("total_chunks") or total_chunks)
    if expected_chunks <= 0:
        return JsonResponse({"error": "Faltan metadatos para completar la subida."}, status=400)
    if total_chunks != expected_chunks:
        return JsonResponse({"error": "La cantidad de partes no coincide."}, status=400)

    missing = [
        index
        for index in range(expected_chunks)
        if not (session_dir / f"{index:06d}.part").exists()
    ]
    if missing:
        return JsonResponse({"error": "Todavía faltan partes del video por subir."}, status=400)

    try:
        assembled_path = session_dir / "assembled.upload"
        with assembled_path.open("wb") as dest:
            for index in range(expected_chunks):
                part_path = session_dir / f"{index:06d}.part"
                with part_path.open("rb") as src:
                    shutil.copyfileobj(src, dest)

        if assembled_path.stat().st_size != total_size:
            return JsonResponse(
                {"error": "El video quedó incompleto al unir las partes. Probá de nuevo."},
                status=400,
            )

        with assembled_path.open("rb") as fh:
            aerial = _create_aerial_map_record(
                farm,
                File(fh, name=meta.get("name") or "video.mp4"),
                request.user,
            )
    finally:
        shutil.rmtree(session_dir, ignore_errors=True)
    return JsonResponse(_serialize_aerial(aerial))


@login_required
def aerial_status(request, pk: int):
    try:
        farm = _get_editable_farm(request, pk)
    except PermissionError:
        return HttpResponseForbidden("No tienes permiso para esta finca.")
    aerial = _refresh_stale_aerial(
        farm.aerial_maps.order_by("-created_at", "-id").first()
    )
    return JsonResponse(_serialize_aerial(aerial))


@login_required
def aerial_image(request, pk: int, aerial_id: int):
    try:
        farm = _get_editable_farm(request, pk)
    except PermissionError:
        return HttpResponseForbidden("No tienes permiso para esta finca.")

    aerial = get_object_or_404(
        FarmAerialMap,
        pk=aerial_id,
        farm=farm,
        status=FarmAerialMap.Status.READY,
    )
    if not aerial.image:
        raise Http404("No hay imagen de mapa aéreo.")

    image_path = Path(aerial.image.path)
    if not image_path.exists():
        raise Http404("No encontré la imagen de mapa aéreo.")

    return FileResponse(image_path.open("rb"), content_type="image/jpeg")


@require_POST
@login_required
def aerial_save_position(request, pk: int):
    try:
        farm = _get_editable_farm(request, pk)
    except PermissionError:
        return HttpResponseForbidden("No tienes permiso para esta finca.")
    aerial = farm.aerial_maps.order_by("-created_at", "-id").first()
    if aerial is None or aerial.status != FarmAerialMap.Status.READY:
        return JsonResponse({"error": "No hay mapa aéreo listo."}, status=400)

    payload = _parse_json_body(request)
    bounds = payload.get("bounds")
    try:
        normalized = _normalize_aerial_bounds(bounds)
    except (TypeError, ValueError, IndexError):
        return JsonResponse(
            {"error": "Se esperaba bounds como [[south, west], [north, east]]."},
            status=400,
        )
    anchors = payload.get("anchors")
    try:
        normalized_anchors = (
            _normalize_aerial_anchors(anchors) if anchors is not None else None
        )
    except (TypeError, ValueError, IndexError):
        return JsonResponse(
            {"error": "Se esperaba anchors como tres puntos [[lat, lng], ...]."},
            status=400,
        )

    aerial.bounds_json = {
        "bounds": normalized,
        "rotation": _normalize_aerial_rotation(payload.get("rotation")),
        "anchors": normalized_anchors,
    }
    aerial.save(update_fields=["bounds_json", "updated_at"])
    return JsonResponse(_serialize_aerial(aerial))


@login_required
def plant_bitacora_api(request, pk: int):
    role = get_user_role(request.user)
    record = get_object_or_404(CropRecord.objects.select_related("farm"), pk=pk)
    if not filter_farms_for_user(Farm.objects.filter(pk=record.farm_id), request.user, role).exists():
        return JsonResponse({"error": "No autorizado"}, status=403)

    entries = (
        AgronomyRecommendation.objects.filter(crop_record_id=pk)
        .order_by("-created_at")[:15]
    )
    data = [
        {
            "id": rec.id,
            "status": rec.status,
            "prompt": rec.prompt[:120],
            "answer_text": rec.answer_text[:300],
            "recommendation_count": len(rec.recommendation_data or []),
            "tasks_created": len(rec.applied_task_ids or []),
            "created_at": timezone.localtime(rec.created_at).isoformat(),
        }
        for rec in entries
    ]
    return JsonResponse({"ok": True, "entries": data})


@require_POST
@login_required
def plant_add_image_api(request, pk: int):
    role = get_user_role(request.user)
    record = get_object_or_404(CropRecord.objects.select_related("farm"), pk=pk)
    if not filter_farms_for_user(Farm.objects.filter(pk=record.farm_id), request.user, role).exists():
        return JsonResponse({"error": "No autorizado"}, status=403)

    uploaded = request.FILES.get("image")
    if not uploaded:
        return JsonResponse({"error": "No se recibió imagen."}, status=400)

    img = CropImage.objects.create(record=record, image=uploaded)
    return JsonResponse({
        "ok": True,
        "url": img.image.url,
        "uploaded_at": timezone.localtime(img.uploaded_at).isoformat(),
    })


@require_POST
@login_required
def crop_identify_api(request):
    """Identifica una planta a partir de una foto (modo Cámara del alta).

    No hay registro aún: recibe la imagen, consulta a Claude (visión) y devuelve
    sugerencias para prellenar el formulario. Pensado para usarse antes de crear
    el CropRecord.
    """
    from .plant_vision import identify_plant_from_image, vision_enabled

    role = get_user_role(request.user)
    if not _can_manage(role):
        return JsonResponse({"error": "No tienes permiso para registrar plantas."}, status=403)

    if not vision_enabled():
        return JsonResponse(
            {"ok": False, "error": "La identificación con IA no está configurada en el servidor."},
            status=200,
        )

    uploaded = request.FILES.get("image")
    if not uploaded:
        return JsonResponse({"error": "No se recibió imagen."}, status=400)

    content_type = getattr(uploaded, "content_type", "") or ""
    if content_type and not content_type.startswith("image/"):
        return JsonResponse({"error": "Solo se permiten imágenes."}, status=400)

    max_bytes = int(getattr(settings, "PLANT_VISION_MAX_BYTES", 8 * 1024 * 1024))
    if uploaded.size and uploaded.size > max_bytes:
        return JsonResponse(
            {"ok": False, "error": "La imagen es muy grande para analizar (máx 8 MB)."},
            status=200,
        )

    result = identify_plant_from_image(uploaded.read(), content_type)
    if not result.get("ok"):
        return JsonResponse(
            {"ok": False, "error": "No se pudo identificar la planta esta vez."},
            status=200,
        )
    return JsonResponse({
        "ok": True,
        "suggestions": result["suggestions"],
        "source": result.get("source", ""),
    })


@require_POST
@login_required
def abono_objective_suggest_api(request):
    """Sugiere el objetivo de una abonada razonando sobre la fórmula NPK.

    La IA intenta inferir el objetivo; si no está disponible, cae a una
    heurística agronómica. Siempre devuelve una sugerencia editable.
    """
    from .plant_vision import suggest_abono_objective

    role = get_user_role(request.user)
    if not _can_manage(role):
        return JsonResponse({"error": "No autorizado"}, status=403)

    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        payload = {}

    fertilizer_type = (str(payload.get("fertilizer_type") or "")).strip().lower()

    def _n(key):
        raw = payload.get(key)
        if raw in (None, ""):
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None

    suggestion = suggest_abono_objective(
        fertilizer_type, _n("npk_n"), _n("npk_p"), _n("npk_k")
    )
    return JsonResponse({"ok": True, **suggestion})


# ---------------------------------------------------------------------------
# Puntos (matas) y color del área del cultivo
# ---------------------------------------------------------------------------

_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


def _serialize_crop_point(point: "CropPoint") -> dict:
    return {
        "id": point.id,
        "lat": float(point.latitude),
        "lon": float(point.longitude),
        "is_estimated": point.is_estimated,
        "source": point.source,
    }


def _crop_area_payload(record: "CropRecord") -> dict:
    """Estado del área tras un cambio de puntos: geojson, color, centroide y puntos."""
    return {
        "ok": True,
        "area_geojson": record.area_geojson,
        "area_color": record.color_or_default(),
        "latitude": float(record.latitude) if record.latitude is not None else None,
        "longitude": float(record.longitude) if record.longitude is not None else None,
        "points": [_serialize_crop_point(p) for p in record.points.all()],
    }


@login_required
def crop_points_api(request, pk: int):
    """GET: lista de puntos. POST: agrega una mata {lat, lon} y recalcula el área."""
    record, err = _plant_for_user_or_403(request, pk)
    if err:
        return err

    if request.method == "GET":
        return JsonResponse(_crop_area_payload(record))

    if request.method != "POST":
        return JsonResponse({"error": "Método no permitido"}, status=405)

    if not _can_manage(get_user_role(request.user)):
        return JsonResponse({"error": "No tienes permiso para editar matas."}, status=403)

    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido"}, status=400)

    try:
        lat = float(payload.get("lat"))
        lon = float(payload.get("lon"))
    except (TypeError, ValueError):
        return JsonResponse({"error": "lat/lon inválidos"}, status=400)
    if not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
        return JsonResponse({"error": "Coordenadas fuera de rango"}, status=400)

    CropPoint.objects.create(
        record=record,
        latitude=round(lat, 6),
        longitude=round(lon, 6),
        source=CropPoint.Source.MANUAL,
    )
    record.recompute_area()
    return JsonResponse(_crop_area_payload(record))


@login_required
def crop_point_delete_api(request, pk: int, point_id: int):
    """POST/DELETE: borra una mata y recalcula el área."""
    record, err = _plant_for_user_or_403(request, pk)
    if err:
        return err
    if request.method not in ("POST", "DELETE"):
        return JsonResponse({"error": "Método no permitido"}, status=405)
    if not _can_manage(get_user_role(request.user)):
        return JsonResponse({"error": "No tienes permiso para editar matas."}, status=403)

    point = record.points.filter(pk=point_id).first()
    if point is None:
        return JsonResponse({"error": "Mata no encontrada"}, status=404)
    point.delete()
    record.recompute_area()
    return JsonResponse(_crop_area_payload(record))


@login_required
def crop_point_confirm_api(request, pk: int, point_id: int):
    """POST: confirma una mata estimada (quita is_estimated). Usado en Fase 3."""
    record, err = _plant_for_user_or_403(request, pk)
    if err:
        return err
    if request.method != "POST":
        return JsonResponse({"error": "Método no permitido"}, status=405)
    if not _can_manage(get_user_role(request.user)):
        return JsonResponse({"error": "No autorizado"}, status=403)
    point = record.points.filter(pk=point_id).first()
    if point is None:
        return JsonResponse({"error": "Mata no encontrada"}, status=404)
    if point.is_estimated:
        point.is_estimated = False
        point.source = CropPoint.Source.MANUAL
        point.save(update_fields=["is_estimated", "source"])
    return JsonResponse(_crop_area_payload(record))


@require_POST
@login_required
def crop_color_api(request, pk: int):
    """POST: actualiza el color del área del cultivo {color: '#RRGGBB'}."""
    record, err = _plant_for_user_or_403(request, pk)
    if err:
        return err
    if not _can_manage(get_user_role(request.user)):
        return JsonResponse({"error": "No autorizado"}, status=403)
    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido"}, status=400)
    color = (str(payload.get("color") or "")).strip()
    if not _HEX_COLOR_RE.match(color):
        return JsonResponse({"error": "Color inválido (usa #RRGGBB)"}, status=400)
    record.area_color = color
    record.save(update_fields=["area_color"])
    return JsonResponse({"ok": True, "area_color": color})


# ---------------------------------------------------------------------------
# Detección de cultivos desde el ortomosaico (Fase 2/3)
# ---------------------------------------------------------------------------

def _farm_for_user_or_403(request, pk: int):
    role = get_user_role(request.user)
    farm = filter_farms_for_user(Farm.objects.filter(pk=pk), request.user, role).first()
    if farm is None:
        return None, JsonResponse({"error": "Finca no encontrada o sin acceso"}, status=404)
    return farm, None


def _serialize_detection_run(run: "CropDetectionRun") -> dict:
    return {
        "id": run.id,
        "status": run.status,
        "error": run.error,
        "result": run.result_json or {},
        "created_at": run.created_at.isoformat(),
    }


@require_POST
@login_required
def crop_detect_start_api(request, pk: int):
    """Lanza una corrida de detección sobre el ortomosaico más reciente de la finca."""
    farm, err = _farm_for_user_or_403(request, pk)
    if err:
        return err
    if not _can_manage(get_user_role(request.user)):
        return JsonResponse({"error": "No autorizado"}, status=403)

    aerial = (
        farm.aerial_maps.filter(status=FarmAerialMap.Status.READY)
        .exclude(image="")
        .order_by("-created_at", "-id")
        .first()
    )
    if aerial is None:
        return JsonResponse(
            {"error": "Esta finca no tiene un ortomosaico listo para analizar."},
            status=400,
        )

    from .aerial_detect import dispatch_detection

    run = CropDetectionRun.objects.create(
        farm=farm,
        aerial_map=aerial,
        status=CropDetectionRun.Status.PENDING,
        created_by=request.user,
    )
    dispatch_detection(run.id)
    return JsonResponse({"ok": True, "run_id": run.id, "status": run.status})


@login_required
def crop_detect_status_api(request, pk: int, run_id: int):
    farm, err = _farm_for_user_or_403(request, pk)
    if err:
        return err
    run = CropDetectionRun.objects.filter(pk=run_id, farm=farm).first()
    if run is None:
        return JsonResponse({"error": "Corrida no encontrada"}, status=404)
    return JsonResponse({"ok": True, **_serialize_detection_run(run)})


@require_POST
@login_required
def crop_detect_confirm_api(request, pk: int, run_id: int):
    """Materializa un CropRecord con los puntos aceptados de una detección."""
    farm, err = _farm_for_user_or_403(request, pk)
    if err:
        return err
    if not _can_manage(get_user_role(request.user)):
        return JsonResponse({"error": "No autorizado"}, status=403)
    run = CropDetectionRun.objects.filter(pk=run_id, farm=farm).first()
    if run is None:
        return JsonResponse({"error": "Corrida no encontrada"}, status=404)

    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido"}, status=400)

    raw_points = payload.get("points") or []
    points = []
    for item in raw_points:
        try:
            lat = float(item["lat"])
            lon = float(item["lon"])
        except (TypeError, ValueError, KeyError):
            continue
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            points.append((
                round(lat, 6),
                round(lon, 6),
                bool(item.get("is_estimated")),
            ))
    if not points:
        return JsonResponse({"error": "No se recibieron matas válidas."}, status=400)

    crop_name = (str(payload.get("crop_name") or "Cafe")).strip()[:80] or "Cafe"
    category = (str(payload.get("category") or "")).strip().lower()
    valid_categories = {c.value for c in CropRecord.PlantCategory}
    if category not in valid_categories:
        category = CropRecord.PlantCategory.CULTIVO
    color = (str(payload.get("color") or "")).strip()
    if not _HEX_COLOR_RE.match(color):
        color = CropRecord.DEFAULT_AREA_COLOR

    detection_source = run.result_json.get("source", "aerial_cv") if run.result_json else "aerial_cv"

    record = CropRecord.objects.create(
        farm=farm,
        crop_name=crop_name,
        category=category,
        planting_date=date.today(),
        location_detail=farm.location or "Detectado desde ortomosaico",
        quantity=len([p for p in points if not p[2]]),
        area_color=color,
        detection_source=detection_source,
        detection_meta=(run.result_json or {}).get("cv", {}),
        created_by=request.user,
    )

    def _src(estimated):
        if estimated:
            return CropPoint.Source.PREDICTED
        if detection_source == "aerial_ai":
            return CropPoint.Source.AERIAL_AI
        return CropPoint.Source.AERIAL_CV

    CropPoint.objects.bulk_create([
        CropPoint(
            record=record,
            latitude=lat,
            longitude=lon,
            is_estimated=estimated,
            source=_src(estimated),
        )
        for lat, lon, estimated in points
    ])
    record.recompute_area()
    return JsonResponse({
        "ok": True,
        "record_id": record.id,
        "detail_url": f"/cultivos/{record.id}/",
    })


# ---------------------------------------------------------------------------
# Cuidados de plantas (riega / abono / poda)
# ---------------------------------------------------------------------------

def _plant_for_user_or_403(request, pk: int):
    role = get_user_role(request.user)
    record = get_object_or_404(
        CropRecord.objects.select_related("farm"), pk=pk
    )
    if not filter_farms_for_user(Farm.objects.filter(pk=record.farm_id), request.user, role).exists():
        return None, JsonResponse({"error": "No autorizado"}, status=403)
    return record, None


def _serialize_care_event(evt: CareEvent) -> dict:
    return {
        "id": evt.id,
        "event_type": evt.event_type,
        "event_date": evt.event_date.isoformat(),
        "note": evt.note,
        "fertilizer_type": evt.fertilizer_type,
        "fertilizer_type_display": evt.get_fertilizer_type_display() if evt.fertilizer_type else "",
        "npk_display": evt.npk_display(),
        "objective": evt.objective,
        "abono_label": evt.abono_label(),
        "created_by": evt.created_by.username if evt.created_by else None,
        "created_at": timezone.localtime(evt.created_at).isoformat(),
    }


@login_required
def plant_care_api(request, pk: int):
    record, err = _plant_for_user_or_403(request, pk)
    if err:
        return err

    if request.method == "POST":
        try:
            payload = json.loads(request.body or b"{}")
        except json.JSONDecodeError:
            return JsonResponse({"error": "JSON inválido"}, status=400)

        event_type = (payload.get("event_type") or "").strip().lower()
        if event_type not in CareEvent.EventType.values:
            return JsonResponse({"error": "event_type inválido"}, status=400)

        event_date_raw = (payload.get("event_date") or "").strip()
        if event_date_raw:
            try:
                event_date = date.fromisoformat(event_date_raw)
            except ValueError:
                return JsonResponse({"error": "event_date inválido"}, status=400)
        else:
            event_date = date.today()

        note = (payload.get("note") or "").strip()[:2000]

        fertilizer_type = ""
        npk_n = npk_p = npk_k = None
        objective = ""
        if event_type == CareEvent.EventType.ABONO:
            fertilizer_type = (payload.get("fertilizer_type") or "").strip().lower()
            if fertilizer_type and fertilizer_type not in CareEvent.FertilizerType.values:
                return JsonResponse({"error": "fertilizer_type inválido"}, status=400)
            objective = (payload.get("objective") or "").strip()[:40]
            if fertilizer_type == CareEvent.FertilizerType.NPK:
                def _npk(key):
                    raw = payload.get(key)
                    if raw in (None, ""):
                        return None
                    try:
                        val = int(raw)
                    except (TypeError, ValueError):
                        raise ValueError(key)
                    if val < 0 or val > 100:
                        raise ValueError(key)
                    return val
                try:
                    npk_n = _npk("npk_n")
                    npk_p = _npk("npk_p")
                    npk_k = _npk("npk_k")
                except ValueError:
                    return JsonResponse({"error": "Valores NPK inválidos (0-100)"}, status=400)

        evt = CareEvent.objects.create(
            crop_record=record,
            event_type=event_type,
            event_date=event_date,
            note=note,
            created_by=request.user,
            fertilizer_type=fertilizer_type,
            npk_n=npk_n,
            npk_p=npk_p,
            npk_k=npk_k,
            objective=objective,
        )
        return JsonResponse({
            "ok": True,
            "event": _serialize_care_event(evt),
            "summary": record.care_summary(),
        })

    events = list(record.care_events.select_related("created_by").all()[:50])
    return JsonResponse({
        "ok": True,
        "summary": record.care_summary(),
        "events": [_serialize_care_event(e) for e in events],
    })


def _parse_recommended_days(text: str) -> int | None:
    """Extrae el primer número de días razonable del texto del agente."""
    import re

    if not text:
        return None
    for match in re.finditer(r"(\d{1,3})\s*(?:d[ií]as|days|d\b)", text, flags=re.IGNORECASE):
        try:
            value = int(match.group(1))
        except ValueError:
            continue
        if 1 <= value <= 365:
            return value
    return None


_PLANT_FIELD_DEFS = {
    "crop_name": {"type": "text", "max": 80, "blank": False},
    "species_name": {"type": "text", "max": 120, "blank": True},
    "variety_name": {"type": "text", "max": 120, "blank": True},
    "category": {"type": "choice", "model_attr": "PlantCategory"},
    "phenological_stage": {"type": "choice", "model_attr": "PhenologicalStage", "blank": True},
    "shade_level": {"type": "choice", "model_attr": "ShadeLevel", "blank": True},
    "health_status": {"type": "choice", "model_attr": "HealthStatus", "blank": True},
    "location_detail": {"type": "text", "max": 200, "blank": False},
    "latitude": {"type": "decimal", "min": -90, "max": 90, "blank": True},
    "longitude": {"type": "decimal", "min": -180, "max": 180, "blank": True},
    "marker_icon": {"type": "text", "max": 40, "blank": True},
    "size": {"type": "decimal", "min": 0, "blank": True},
    "quantity": {"type": "int", "min": 0, "blank": False},
    "soil_notes": {"type": "text", "max": 10000, "blank": True},
    "planting_date": {"type": "date", "blank": False},
    "last_pruning_date": {"type": "date", "blank": True},
    "last_fertilization_date": {"type": "date", "blank": True},
}


def _coerce_plant_field(name: str, raw):
    spec = _PLANT_FIELD_DEFS[name]
    kind = spec["type"]
    blank = spec.get("blank", False)
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        if blank:
            if kind in ("decimal", "int", "date"):
                return None
            return ""
        raise ValueError(f"{name}: requerido")
    if kind == "text":
        value = str(raw).strip()
        max_len = spec.get("max")
        if max_len and len(value) > max_len:
            raise ValueError(f"{name}: máximo {max_len} caracteres")
        return value
    if kind == "choice":
        choices_cls = getattr(CropRecord, spec["model_attr"])
        valid = {v for v, _ in choices_cls.choices}
        value = str(raw).strip()
        if value not in valid:
            raise ValueError(f"{name}: opción inválida")
        return value
    if kind == "int":
        try:
            value = int(raw)
        except (TypeError, ValueError):
            raise ValueError(f"{name}: número inválido")
        if spec.get("min") is not None and value < spec["min"]:
            raise ValueError(f"{name}: mínimo {spec['min']}")
        return value
    if kind == "decimal":
        from decimal import Decimal, InvalidOperation
        try:
            value = Decimal(str(raw).replace(",", "."))
        except (InvalidOperation, TypeError):
            raise ValueError(f"{name}: número inválido")
        if spec.get("min") is not None and value < spec["min"]:
            raise ValueError(f"{name}: mínimo {spec['min']}")
        if spec.get("max") is not None and value > spec["max"]:
            raise ValueError(f"{name}: máximo {spec['max']}")
        return value
    if kind == "date":
        if isinstance(raw, str):
            try:
                return date.fromisoformat(raw.strip())
            except ValueError:
                raise ValueError(f"{name}: fecha inválida (YYYY-MM-DD)")
        raise ValueError(f"{name}: fecha inválida")
    raise ValueError(f"{name}: tipo no soportado")


@require_POST
@login_required
def plant_update_inline_api(request, pk: int):
    record, err = _plant_for_user_or_403(request, pk)
    if err:
        return err
    if not _can_manage(get_user_role(request.user)):
        return JsonResponse({"error": "No autorizado"}, status=403)

    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido"}, status=400)
    if not isinstance(payload, dict) or not payload:
        return JsonResponse({"error": "Sin campos para actualizar"}, status=400)

    update_fields = []
    for field_name, raw in payload.items():
        if field_name not in _PLANT_FIELD_DEFS:
            return JsonResponse({"error": f"Campo no editable: {field_name}"}, status=400)
        try:
            value = _coerce_plant_field(field_name, raw)
        except ValueError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
        setattr(record, field_name, value)
        update_fields.append(field_name)

    if not update_fields:
        return JsonResponse({"error": "Sin cambios"}, status=400)
    record.save(update_fields=update_fields)

    def _fmt_date(d):
        return d.isoformat() if d else None

    return JsonResponse({
        "ok": True,
        "fields": {
            "crop_name": record.crop_name or "",
            "species_name": record.species_name or "",
            "variety_name": record.variety_name or "",
            "category": record.category,
            "category_display": record.get_category_display(),
            "phenological_stage": record.phenological_stage or "",
            "phenological_stage_display": record.get_phenological_stage_display() or "",
            "shade_level": record.shade_level or "",
            "shade_level_display": record.get_shade_level_display() or "",
            "health_status": record.health_status or "",
            "health_status_display": record.get_health_status_display() or "",
            "location_detail": record.location_detail or "",
            "size": str(record.size) if record.size is not None else "",
            "size_display": str(record.size) if record.size is not None else "-",
            "quantity": record.quantity,
            "soil_notes": record.soil_notes or "",
            "planting_date": _fmt_date(record.planting_date),
            "last_pruning_date": _fmt_date(record.last_pruning_date),
            "last_fertilization_date": _fmt_date(record.last_fertilization_date),
            "latitude": str(record.latitude) if record.latitude is not None else None,
            "longitude": str(record.longitude) if record.longitude is not None else None,
        },
    })


@require_POST
@login_required
def plant_care_frequency_api(request, pk: int):
    record, err = _plant_for_user_or_403(request, pk)
    if err:
        return err
    if not _can_manage(get_user_role(request.user)):
        return JsonResponse({"error": "No autorizado"}, status=403)

    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido"}, status=400)

    metric = (payload.get("metric") or "").strip().lower()
    field_map = {
        "water": "watering_frequency_days",
        "fertilizer": "fertilization_frequency_days",
        "pruning": "pruning_frequency_days",
    }
    if metric not in field_map:
        return JsonResponse({"error": "metric inválido"}, status=400)

    days_raw = payload.get("days")
    try:
        days = int(days_raw)
    except (TypeError, ValueError):
        return JsonResponse({"error": "days inválido"}, status=400)
    if days < 1 or days > 365:
        return JsonResponse({"error": "days fuera de rango"}, status=400)

    field = field_map[metric]
    setattr(record, field, days)
    update_fields = [field]
    if metric == "fertilizer":
        record.ai_fertilization_recommended_days = None
        update_fields.append("ai_fertilization_recommended_days")
    record.save(update_fields=update_fields)
    return JsonResponse({"ok": True, "summary": record.care_summary()})


@require_POST
@login_required
def plant_recommend_fertilization_api(request, pk: int):
    record, err = _plant_for_user_or_403(request, pk)
    if err:
        return err

    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        payload = {}

    user_freq_raw = payload.get("user_frequency_days")
    user_freq = None
    if user_freq_raw not in (None, ""):
        try:
            user_freq = int(user_freq_raw)
        except (TypeError, ValueError):
            return JsonResponse({"error": "user_frequency_days inválido"}, status=400)
        if user_freq < 1 or user_freq > 365:
            return JsonResponse({"error": "user_frequency_days fuera de rango"}, status=400)
        record.fertilization_frequency_days = user_freq

    forecasts = list(record.farm.weather_forecasts.all()[:7])
    prompt = (
        f"Quiero recomendación de frecuencia de abonadas para esta planta. "
        f"Cultivo: {record.crop_name or '-'}. Especie: {record.species_name or '-'}. "
        f"Variedad: {record.variety_name or '-'}. "
        f"Etapa: {record.get_phenological_stage_display() or '-'}. "
        f"Tipo: {record.get_category_display()}. "
        f"Tamaño: {record.size or '-'} m. "
        f"Notas suelo: {(record.soil_notes or '').strip()[:300]}. "
    )
    if user_freq:
        prompt += f"El productor puede abonar cada {user_freq} días como máximo. "
    prompt += (
        "Responde en español, máximo 4 líneas. "
        "INDISPENSABLE: incluye una línea con el formato exacto "
        "'Frecuencia recomendada: N días' donde N es un entero. "
        "Justifica brevemente según especie, etapa y suelo."
    )

    result = call_host_agronomy_agent(
        farm=record.farm,
        farm_tags=list(record.farm.tags.all()),
        prompt=prompt,
        crop_records=[record],
        selected_record=record,
        forecasts=forecasts,
        recommendations=[],
        documents=[],
        plant_data_gaps=[],
    )

    if not result:
        return JsonResponse({"error": "Agente IA no configurado (AGRONOMY_AGENT_URL)."}, status=503)
    if not result.get("ok"):
        return JsonResponse({"error": result.get("error") or "Agente devolvió error."}, status=502)

    answer = (result.get("answer_text") or "").strip()
    recommended_days = _parse_recommended_days(answer)
    record.ai_fertilization_recommendation = answer
    record.ai_fertilization_recommended_days = recommended_days
    record.ai_fertilization_generated_at = timezone.now()
    update_fields = [
        "ai_fertilization_recommendation",
        "ai_fertilization_recommended_days",
        "ai_fertilization_generated_at",
    ]
    if user_freq:
        update_fields.append("fertilization_frequency_days")
    record.save(update_fields=update_fields)

    return JsonResponse({
        "ok": True,
        "answer_text": answer,
        "recommended_days": recommended_days,
        "summary": record.care_summary(),
    })


# ---------------------------------------------------------------------------
# Histórico climático
# ---------------------------------------------------------------------------

@login_required
def farm_humidity_history_api(request, pk: int):
    from . import climate as climate_service

    role = get_user_role(request.user)
    farm = get_object_or_404(filter_farms_for_user(Farm.objects.all(), request.user, role), pk=pk)
    try:
        years_param = int(request.GET.get("years", "5"))
    except ValueError:
        years_param = 5
    years_param = max(1, min(30, years_param))
    data = climate_service.fetch_humidity_monthly(farm, years=years_param)
    if not data:
        return JsonResponse({"ok": False, "error": "No se pudo obtener humedad."}, status=502)
    return JsonResponse({"ok": True, **data})


@login_required
def farm_harvest_history_api(request, pk: int):
    from . import climate as climate_service

    role = get_user_role(request.user)
    farm = get_object_or_404(filter_farms_for_user(Farm.objects.all(), request.user, role), pk=pk)
    try:
        years_param = int(request.GET.get("years", "5"))
    except ValueError:
        years_param = 5
    years_param = max(1, min(30, years_param))
    data = climate_service.aggregate_harvest_monthly(farm, years=years_param)
    return JsonResponse({"ok": True, **data})


@login_required
def farm_climate_history_api(request, pk: int):
    from . import climate as climate_service

    role = get_user_role(request.user)
    farm = get_object_or_404(filter_farms_for_user(Farm.objects.all(), request.user, role), pk=pk)

    force = request.GET.get("refresh") == "1"
    try:
        years_param = int(request.GET.get("years", "5"))
    except ValueError:
        years_param = 5
    years_param = max(1, min(30, years_param))
    # Refresca si: pidieron force, no hay cache, está stale, o piden más años de los cacheados.
    cached_years = FarmClimateMonthly.objects.filter(farm=farm).values_list("year", flat=True).distinct().count()
    needs_more_years = years_param > cached_years
    if force or needs_more_years or climate_service.is_history_stale(farm):
        climate_service.refresh_farm_climate_history(farm, years=years_param)

    data = climate_service.serialize_history(farm)
    # Forecast tail viene de DB (auto-refresca si stale > 6h)
    data["forecast_7d"] = climate_service.get_forecast_tail(farm, days=7)
    last = FarmClimateMonthly.objects.filter(farm=farm).order_by("-last_synced_at").first()
    data["last_synced_at"] = (
        timezone.localtime(last.last_synced_at).isoformat() if last else None
    )
    return JsonResponse({"ok": True, **data})


# ---------------------------------------------------------------------------
# Escaneos 3D georreferenciados (iPhone → GLB/USDZ)
# ---------------------------------------------------------------------------

_SCAN3D_MAX_BYTES = 80 * 1024 * 1024
_SCAN3D_ALLOWED_EXT = {".glb", ".gltf", ".usdz"}


def _serialize_scan3d(scan: FarmScan3D) -> dict:
    return {
        "id": scan.id,
        "name": scan.name,
        "description": scan.description,
        "lat": float(scan.latitude),
        "lon": float(scan.longitude),
        "model_url": scan.model_file.url if scan.model_file else None,
        "poster_url": scan.poster_image.url if scan.poster_image else None,
        "file_size_bytes": scan.file_size_bytes,
        "created_by": scan.created_by.username if scan.created_by else None,
        "created_at": timezone.localtime(scan.created_at).isoformat(),
    }


@login_required
def farm_scans_3d_api(request, pk: int):
    role = get_user_role(request.user)
    farm = get_object_or_404(filter_farms_for_user(Farm.objects.all(), request.user, role), pk=pk)

    if request.method == "POST":
        if not _can_manage(role):
            return JsonResponse({"error": "No tienes permiso para subir escaneos."}, status=403)
        uploaded = request.FILES.get("model_file")
        if not uploaded:
            return JsonResponse({"error": "Falta el archivo model_file."}, status=400)
        ext = Path(uploaded.name).suffix.lower()
        if ext not in _SCAN3D_ALLOWED_EXT:
            return JsonResponse({"error": f"Formato no permitido ({ext}). Use GLB, GLTF o USDZ."}, status=400)
        if uploaded.size > _SCAN3D_MAX_BYTES:
            mb = _SCAN3D_MAX_BYTES // (1024 * 1024)
            return JsonResponse({"error": f"El archivo excede {mb} MB."}, status=400)

        name = (request.POST.get("name") or uploaded.name).strip()[:120]
        description = (request.POST.get("description") or "").strip()[:2000]
        try:
            lat = Decimal(request.POST.get("latitude") or "")
            lon = Decimal(request.POST.get("longitude") or "")
        except Exception:
            return JsonResponse({"error": "latitude/longitude inválidos."}, status=400)

        scan = FarmScan3D.objects.create(
            farm=farm,
            name=name,
            description=description,
            latitude=lat,
            longitude=lon,
            model_file=uploaded,
            poster_image=request.FILES.get("poster_image") or None,
            file_size_bytes=uploaded.size,
            created_by=request.user,
        )
        return JsonResponse({"ok": True, "scan": _serialize_scan3d(scan)})

    scans = list(farm.scans_3d.select_related("created_by").all())
    return JsonResponse({"ok": True, "scans": [_serialize_scan3d(s) for s in scans]})


@require_POST
@login_required
def farm_scan_3d_delete_api(request, pk: int, scan_id: int):
    role = get_user_role(request.user)
    if not _can_manage(role):
        return JsonResponse({"error": "No tienes permiso para eliminar escaneos."}, status=403)
    farm = get_object_or_404(filter_farms_for_user(Farm.objects.all(), request.user, role), pk=pk)
    scan = get_object_or_404(FarmScan3D, pk=scan_id, farm=farm)
    scan.model_file.delete(save=False)
    if scan.poster_image:
        scan.poster_image.delete(save=False)
    scan.delete()
    return JsonResponse({"ok": True, "id": scan_id})


# ---------------------------------------------------------------------------
# Registro rápido por QR
# ---------------------------------------------------------------------------

@login_required
def farm_quickreg(request, pk: int):
    """Página de admin: genera / revoca tokens QR para una finca."""
    role = get_user_role(request.user)
    if not _can_manage(role):
        return HttpResponseForbidden("No tienes permiso para esta acción.")
    farm = get_object_or_404(
        filter_farms_for_user(Farm.objects.all(), request.user, role),
        pk=pk,
    )
    tokens = farm.quick_register_tokens.select_related("created_by").order_by("-created_at")[:10]
    modal_mode = request.GET.get("modal") == "1"
    return render(request, "fincas/farm_quickreg.html", {
        "farm": farm,
        "tokens": tokens,
        "hide_chrome": modal_mode,
        "modal_mode": modal_mode,
    })


@require_POST
@login_required
def farm_quickreg_generate(request, pk: int):
    """Crea un nuevo token QR para la finca."""
    role = get_user_role(request.user)
    if not _can_manage(role):
        return HttpResponseForbidden("No tienes permiso para esta acción.")
    farm = get_object_or_404(
        filter_farms_for_user(Farm.objects.all(), request.user, role),
        pk=pk,
    )
    token = FarmQuickRegisterToken.objects.create(farm=farm, created_by=request.user)
    modal_suffix = "&modal=1" if (request.GET.get("modal") == "1" or request.POST.get("modal") == "1") else ""
    return redirect(f"{reverse('farm_quickreg', args=[farm.pk])}?token={token.token}{modal_suffix}")


@require_POST
@login_required
def farm_quickreg_toggle(request, pk: int, token_id: int):
    """Activa o desactiva un token QR."""
    role = get_user_role(request.user)
    if not _can_manage(role):
        return HttpResponseForbidden("No tienes permiso para esta acción.")
    farm = get_object_or_404(
        filter_farms_for_user(Farm.objects.all(), request.user, role),
        pk=pk,
    )
    token = get_object_or_404(FarmQuickRegisterToken, pk=token_id, farm=farm)
    token.is_active = not token.is_active
    token.save(update_fields=["is_active"])
    modal_suffix = "?modal=1" if (request.GET.get("modal") == "1" or request.POST.get("modal") == "1") else ""
    return redirect(reverse("farm_quickreg", args=[farm.pk]) + modal_suffix)


def quickreg_form(request, token: str):
    """Página pública de registro rápido — no requiere autenticación."""
    qr_token = get_object_or_404(FarmQuickRegisterToken, token=token, is_active=True)
    farm = qr_token.farm
    error = None
    if request.method == "POST":
        username = request.POST.get("username", "").strip().lower()
        first_name = request.POST.get("first_name", "").strip()
        last_name = request.POST.get("last_name", "").strip()
        whatsapp = request.POST.get("whatsapp", "").strip()

        if not username:
            error = "El nombre de usuario es obligatorio."
        else:
            user, was_new = User.objects.get_or_create(
                username=username,
                defaults={
                    "first_name": first_name,
                    "last_name": last_name,
                },
            )
            if not was_new:
                if first_name:
                    user.first_name = first_name
                if last_name:
                    user.last_name = last_name
                user.save(update_fields=["first_name", "last_name"])

            profile = getattr(user, "profile", None)
            if profile is None:
                from .models import Profile
                profile = Profile.objects.create(user=user)
            if whatsapp:
                profile.whatsapp = whatsapp
                profile.save(update_fields=["whatsapp"])

            farm.harvesters.add(user)
            if farm.organization:
                farm.organization.members.add(user)

            QuickRegistration.objects.create(token=qr_token, user=user, was_new_user=was_new)

            return redirect(reverse("quickreg_success", args=[token]))

    recent = qr_token.registrations.select_related("user").order_by("-registered_at")[:5]
    return render(request, "fincas/quickreg_form.html", {
        "farm": farm,
        "token": qr_token,
        "error": error,
        "recent": recent,
    })


def quickreg_success(request, token: str):
    """Página de éxito tras el registro rápido."""
    qr_token = get_object_or_404(FarmQuickRegisterToken, token=token)
    return render(request, "fincas/quickreg_success.html", {
        "farm": qr_token.farm,
    })
