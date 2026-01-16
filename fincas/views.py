from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db.models import Count, Max, Q, Sum
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .access import (
    filter_farms_for_user,
    filter_reports_for_user,
    filter_tasks_for_user,
    get_user_organizations,
)
from .forms import (
    FarmForm,
    CropRecordForm,
    HarvestCounterAssignForm,
    HarvestCounterStartForm,
    HarvestStepDateForm,
    HarvestStepFarmForm,
    HarvestStepQuantityForm,
    OrganizationForm,
    TaskForm,
    TaskQuickCreateForm,
    TaskStatusForm,
    UserCreateForm,
    UserEditForm,
    UserSettingsForm,
)
from .models import (
    Farm,
    CropImage,
    CropRecord,
    HarvestAllocation,
    HarvestReport,
    Organization,
    Role,
    Task,
    TaskComment,
    TaskStatus,
)
from .roles import get_user_role
from .services import update_farm_geodata


def _can_manage_farms(role: str | None) -> bool:
    return role in (Role.ADMIN, Role.PEON_ADMIN, Role.SUPER_ADMIN)


def _can_manage_tasks(role: str | None) -> bool:
    return role in (Role.ADMIN, Role.PEON_ADMIN, Role.SUPER_ADMIN)


def _can_move_tasks(role: str | None) -> bool:
    return role in (Role.ADMIN, Role.PEON_ADMIN, Role.COSECHADOR, Role.SUPER_ADMIN)


def _save_crop_images(record: CropRecord, files) -> None:
    for uploaded in files:
        CropImage.objects.create(record=record, image=uploaded)


@login_required
def home(request):
    role = get_user_role(request.user)
    user_orgs = get_user_organizations(request.user)
    if role in (Role.ADMIN, Role.SUPER_ADMIN):
        if not user_orgs.exists():
            return redirect(f"{reverse('organization_list')}?required=1")
    return redirect("farm_list")


@login_required
def farm_list(request):
    role = get_user_role(request.user)
    organizations = get_user_organizations(request.user)
    organization_queryset = (
        Organization.objects.order_by("name") if role == Role.SUPER_ADMIN else organizations
    )
    show_org_filter = role == Role.SUPER_ADMIN or organizations.count() > 1
    selected_org_id = (request.GET.get("org") or "").strip()
    pending_filter = Q(tasks__status__isnull=True) | ~Q(tasks__status__name__iexact="Listo")
    farms_qs = filter_farms_for_user(Farm.objects.all(), request.user, role)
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
        farms_qs.annotate(pending_count=Count("tasks", filter=pending_filter)).order_by("name")
    )
    farms_map = []
    for farm in farms:
        if not farm.area_polygon and farm.latitude is None and farm.longitude is None:
            continue
        farms_map.append(
            {
                "id": farm.id,
                "name": farm.name,
                "latitude": farm.latitude,
                "longitude": farm.longitude,
                "polygon": farm.area_polygon,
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


@login_required
def farm_create(request):
    role = get_user_role(request.user)
    if not _can_manage_farms(role):
        return HttpResponseForbidden("No tienes permiso para crear fincas.")
    organizations = get_user_organizations(request.user)
    if role != Role.SUPER_ADMIN and not organizations.exists():
        return redirect("organization_list")
    organization_queryset = (
        Organization.objects.order_by("name") if role == Role.SUPER_ADMIN else organizations
    )
    show_organization = role == Role.SUPER_ADMIN or organizations.count() > 1
    if request.method == "POST":
        form = FarmForm(
            request.POST,
            show_organization=show_organization,
            organization_queryset=organization_queryset,
        )
        if show_organization and role != Role.SUPER_ADMIN and "organization" in form.fields:
            form.fields["organization"].required = True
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
        form = FarmForm(
            show_organization=show_organization,
            organization_queryset=organization_queryset,
        )
        if show_organization and role != Role.SUPER_ADMIN and "organization" in form.fields:
            form.fields["organization"].required = True
    return render(
        request,
        "fincas/farm_form.html",
        {"form": form, "title": "Nueva finca", "pending_tasks": None},
    )


@login_required
def farm_edit(request, pk: int):
    role = get_user_role(request.user)
    if not _can_manage_farms(role):
        return HttpResponseForbidden("No tienes permiso para editar fincas.")
    organizations = get_user_organizations(request.user)
    farm = get_object_or_404(
        filter_farms_for_user(Farm.objects.all(), request.user, role), pk=pk
    )
    organization_queryset = (
        Organization.objects.order_by("name") if role == Role.SUPER_ADMIN else organizations
    )
    show_organization = role == Role.SUPER_ADMIN or organizations.count() > 1
    pending_filter = Q(status__isnull=True) | ~Q(status__name__iexact="Listo")
    pending_tasks = (
        Task.objects.select_related("status", "assigned_to")
        .filter(farm=farm)
        .filter(pending_filter)
        .order_by("due_date", "title")
    )
    if request.method == "POST":
        form = FarmForm(
            request.POST,
            instance=farm,
            show_organization=show_organization,
            organization_queryset=organization_queryset,
        )
        if show_organization and role != Role.SUPER_ADMIN and "organization" in form.fields:
            form.fields["organization"].required = True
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
        form = FarmForm(
            instance=farm,
            show_organization=show_organization,
            organization_queryset=organization_queryset,
        )
        if show_organization and role != Role.SUPER_ADMIN and "organization" in form.fields:
            form.fields["organization"].required = True
    return render(
        request,
        "fincas/farm_form.html",
        {
            "form": form,
            "title": "Editar todo",
            "pending_tasks": pending_tasks,
            "farm": farm,
        },
    )


@login_required
def farm_detail(request, pk: int):
    role = get_user_role(request.user)
    farm = get_object_or_404(
        filter_farms_for_user(Farm.objects.all(), request.user, role), pk=pk
    )
    crop_records = CropRecord.objects.filter(farm=farm).prefetch_related("images")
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
    return render(
        request,
        "fincas/farm_detail.html",
        {
            "farm": farm,
            "crop_records": crop_records,
            "pending_tasks": pending_tasks,
            "all_tasks": all_tasks,
            "title": "Detalle de finca",
        },
    )


@login_required
def crop_record_create(request):
    role = get_user_role(request.user)
    if not _can_manage_farms(role):
        return HttpResponseForbidden("No tienes permiso para crear cultivos.")
    farm_queryset = filter_farms_for_user(Farm.objects.order_by("name"), request.user, role)
    initial = {}
    farm_id = request.GET.get("farm_id")
    if farm_id:
        try:
            farm_id_value = int(farm_id)
        except ValueError:
            farm_id_value = None
        if farm_id_value:
            initial["farm"] = farm_queryset.filter(pk=farm_id_value).first()
    if request.method == "POST":
        form = CropRecordForm(request.POST, request.FILES, farm_queryset=farm_queryset)
        if form.is_valid():
            record = form.save(commit=False)
            record.created_by = request.user
            record.save()
            images = form.cleaned_data.get("images") or []
            _save_crop_images(record, images)
            return redirect("farm_detail", pk=record.farm_id)
    else:
        form = CropRecordForm(initial=initial, farm_queryset=farm_queryset)
    return render(
        request,
        "fincas/crop_record_form.html",
        {"form": form, "title": "Nuevo cultivo", "record": None},
    )


@login_required
def crop_record_edit(request, pk: int):
    role = get_user_role(request.user)
    if not _can_manage_farms(role):
        return HttpResponseForbidden("No tienes permiso para editar cultivos.")
    record = get_object_or_404(
        CropRecord.objects.select_related("farm").prefetch_related("images"),
        pk=pk,
    )
    farm_queryset = filter_farms_for_user(Farm.objects.order_by("name"), request.user, role)
    if not farm_queryset.filter(pk=record.farm_id).exists():
        return HttpResponseForbidden("No tienes permiso para editar este cultivo.")
    if request.method == "POST":
        form = CropRecordForm(
            request.POST, request.FILES, instance=record, farm_queryset=farm_queryset
        )
        if form.is_valid():
            record = form.save()
            images = form.cleaned_data.get("images") or []
            _save_crop_images(record, images)
            return redirect("farm_detail", pk=record.farm_id)
    else:
        form = CropRecordForm(instance=record, farm_queryset=farm_queryset)
    return render(
        request,
        "fincas/crop_record_form.html",
        {"form": form, "title": "Editar cultivo", "record": record},
    )


@require_POST
@login_required
def crop_record_delete(request, pk: int):
    role = get_user_role(request.user)
    if not _can_manage_farms(role):
        return HttpResponseForbidden("No tienes permiso para eliminar cultivos.")
    record = get_object_or_404(
        CropRecord.objects.select_related("farm"), pk=pk
    )
    farm_queryset = filter_farms_for_user(Farm.objects.all(), request.user, role)
    if not farm_queryset.filter(pk=record.farm_id).exists():
        return HttpResponseForbidden("No tienes permiso para eliminar este cultivo.")
    farm_id = record.farm_id
    record.delete()
    return redirect("farm_detail", pk=farm_id)


@login_required
def organization_list(request):
    role = get_user_role(request.user)
    if role not in (Role.ADMIN, Role.SUPER_ADMIN):
        return HttpResponseForbidden("No tienes permiso para ver organizaciones.")

    user_orgs = get_user_organizations(request.user)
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

    return render(
        request,
        "fincas/organization_list.html",
        {
            "organizations": organizations,
            "form": form,
            "can_create": can_create,
            "can_delete_orgs": role in (Role.ADMIN, Role.SUPER_ADMIN),
            "requires_org": request.GET.get("required") == "1" and not user_orgs.exists(),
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
    if not _can_manage_farms(role):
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
    if not _can_manage_tasks(role):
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

            if scheduled_dates:
                for scheduled_date in scheduled_dates:
                    task = Task(
                        title=form.cleaned_data["title"],
                        farm=form.cleaned_data["farm"],
                        due_date=form.cleaned_data["due_date"],
                        scheduled_date=scheduled_date,
                    )
                    task.save()
            else:
                task = Task(
                    title=form.cleaned_data["title"],
                    farm=form.cleaned_data["farm"],
                    due_date=form.cleaned_data["due_date"],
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
    if not _can_manage_tasks(role):
        return HttpResponseForbidden("No tienes permiso para editar tareas.")
    task = get_object_or_404(
        filter_tasks_for_user(Task.objects.select_related("farm"), request.user, role), pk=pk
    )
    farm_queryset = filter_farms_for_user(Farm.objects.order_by("name"), request.user, role)
    if request.method == "POST":
        form = TaskForm(request.POST, instance=task, allow_status=True, farm_queryset=farm_queryset)
        if form.is_valid():
            form.save()
            return redirect("task_week")
    else:
        form = TaskForm(instance=task, allow_status=True, farm_queryset=farm_queryset)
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

    return render(
        request,
        "fincas/task_week.html",
        {
            "days": days,
            "week_offset": week_offset,
            "start": start,
            "end": end,
            "no_date_tasks": no_date_tasks,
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
    current = grid_start
    while current <= grid_end:
        week = []
        for _ in range(7):
            week.append(
                {
                    "date": current,
                    "tasks": tasks_by_day.get(current, []),
                    "in_month": current.month == month,
                }
            )
            current += timedelta(days=1)
        weeks.append(week)

    weekday_labels = ["Lun", "Mar", "Mie", "Jue", "Vie", "Sab", "Dom"]
    return render(
        request,
        "fincas/task_month.html",
        {
            "weeks": weeks,
            "weekday_labels": weekday_labels,
            "month_start": month_start,
            "month_end": month_end,
            "month_offset": month_offset,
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
    mode = (request.GET.get("mode") or "day").strip().lower()
    if mode not in {"day", "counter"}:
        mode = "day"
    base_url = reverse("my_week")

    if mode == "counter":
        session_key = "harvest_counter"
        if request.GET.get("reset") == "1":
            request.session.pop(session_key, None)

        wizard = request.session.get(session_key, {})
        counter_step = request.POST.get("counter_step") or request.GET.get("counter_step")
        if not counter_step:
            counter_step = (
                "assign" if wizard.get("report_date") and wizard.get("farm_id") else "start"
            )
        if counter_step not in {"start", "assign"}:
            counter_step = "start"

        farm_queryset = filter_farms_for_user(Farm.objects.order_by("name"), request.user, role)

        if counter_step == "assign" and (not wizard.get("report_date") or not wizard.get("farm_id")):
            return redirect(f"{base_url}?mode=counter")

        report_date_value = timezone.localdate()
        report_date_raw = wizard.get("report_date")
        if report_date_raw:
            try:
                report_date_value = date.fromisoformat(report_date_raw)
            except ValueError:
                report_date_value = timezone.localdate()

        farm = None
        farm_id = wizard.get("farm_id")
        if farm_id:
            farm = farm_queryset.filter(pk=farm_id).first()
            if farm is None:
                wizard.pop("farm_id", None)
                request.session[session_key] = wizard
                return redirect(f"{base_url}?mode=counter")

        allocations_raw = wizard.get("allocations") or []
        assigned_ids = []
        for item in allocations_raw:
            try:
                assigned_ids.append(int(item.get("harvester_id")))
            except (TypeError, ValueError):
                continue

        harvesters = User.objects.none()
        if farm and farm.organization_id:
            harvesters = (
                User.objects.select_related("profile")
                .filter(
                    profile__role=Role.COSECHADOR,
                    profile__organizations=farm.organization,
                )
                .order_by("username")
                .distinct()
            )
        remaining_harvesters = harvesters.exclude(id__in=assigned_ids)

        if request.method == "POST":
            if counter_step == "start":
                form = HarvestCounterStartForm(request.POST, farm_queryset=farm_queryset)
                if form.is_valid():
                    report_date = form.cleaned_data["report_date"]
                    farm = form.cleaned_data["farm"]
                    wizard = {
                        "report_date": report_date.isoformat(),
                        "farm_id": farm.id if farm else None,
                        "allocations": [],
                    }
                    request.session[session_key] = wizard
                    return redirect(f"{base_url}?mode=counter&counter_step=assign")
            else:
                form = HarvestCounterAssignForm(
                    request.POST, harvester_queryset=remaining_harvesters
                )
                if form.is_valid():
                    harvester = form.cleaned_data["harvester"]
                    quantity = form.cleaned_data["quantity"]
                    allocations = wizard.get("allocations") or []
                    allocations.append(
                        {
                            "harvester_id": harvester.id,
                            "quantity": str(quantity),
                        }
                    )
                    wizard["allocations"] = allocations
                    request.session[session_key] = wizard

                    assigned_ids = [int(item["harvester_id"]) for item in allocations]
                    remaining_harvesters = harvesters.exclude(id__in=assigned_ids)
                    if not remaining_harvesters.exists():
                        total = Decimal("0")
                        for item in allocations:
                            try:
                                total += Decimal(str(item.get("quantity") or "0"))
                            except (TypeError, ValueError):
                                continue
                        if farm:
                            report = HarvestReport.objects.create(
                                farm=farm,
                                report_date=report_date_value,
                                quantity=total,
                                unit="cajuelas",
                                created_by=request.user,
                            )
                            for item in allocations:
                                try:
                                    quantity_value = Decimal(str(item.get("quantity") or "0"))
                                except (TypeError, ValueError):
                                    quantity_value = Decimal("0")
                                HarvestAllocation.objects.create(
                                    report=report,
                                    harvester_id=item.get("harvester_id"),
                                    quantity=quantity_value,
                                )
                        request.session.pop(session_key, None)
                        return redirect(f"{base_url}?mode=counter&done=1")
                    return redirect(f"{base_url}?mode=counter&counter_step=assign")
        else:
            if counter_step == "start":
                initial = {"report_date": report_date_value}
                if farm:
                    initial["farm"] = farm
                form = HarvestCounterStartForm(initial=initial, farm_queryset=farm_queryset)
            else:
                form = HarvestCounterAssignForm(harvester_queryset=remaining_harvesters)

        allocation_items = []
        if assigned_ids:
            harvesters_map = {
                harvester.id: harvester
                for harvester in User.objects.filter(id__in=assigned_ids).order_by("username")
            }
            for item in allocations_raw:
                try:
                    harvester_id = int(item.get("harvester_id"))
                except (TypeError, ValueError):
                    continue
                try:
                    quantity_value = Decimal(str(item.get("quantity") or "0"))
                except (TypeError, ValueError):
                    quantity_value = Decimal("0")
                allocation_items.append(
                    {
                        "harvester": harvesters_map.get(harvester_id),
                        "quantity": quantity_value,
                    }
                )

        total_quantity = Decimal("0")
        for item in allocation_items:
            total_quantity += item["quantity"]

        farms_geo = []
        if counter_step == "start":
            farms_geo = list(
                farm_queryset.exclude(latitude__isnull=True, longitude__isnull=True).values(
                    "id", "name", "latitude", "longitude"
                )
            )

        return render(
            request,
            "fincas/harvest_dashboard.html",
            {
                "title": "Cosecha",
                "mode": mode,
                "counter_step": counter_step,
                "counter_form": form,
                "counter_done": request.GET.get("done") == "1",
                "counter_no_harvesters": bool(farm) and not harvesters.exists(),
                "counter_remaining": remaining_harvesters.count(),
                "counter_allocations": allocation_items,
                "counter_total": total_quantity,
                "counter_summary": {
                    "report_date": report_date_value if wizard.get("report_date") else None,
                    "farm": farm,
                },
                "farms_geo": farms_geo,
                "keep_farm_selection": bool(wizard.get("farm_id")),
                "chart_points": chart_points,
            },
        )

    session_key = "harvest_wizard"
    if request.GET.get("reset") == "1":
        request.session.pop(session_key, None)

    wizard = request.session.get(session_key, {})

    step = request.POST.get("step") or request.GET.get("step") or "1"
    if step not in {"1", "2", "3"}:
        step = "1"

    if step == "2" and not wizard.get("report_date"):
        return redirect(f"{base_url}?mode=day")
    if step == "3":
        if not wizard.get("report_date"):
            return redirect(f"{base_url}?mode=day")
        if not wizard.get("farm_id"):
            return redirect(f"{base_url}?mode=day&step=2")

    farm_queryset = filter_farms_for_user(Farm.objects.order_by("name"), request.user, role)

    if request.method == "POST":
        if step == "1":
            form = HarvestStepDateForm(request.POST)
            if form.is_valid():
                report_date = form.cleaned_data["report_date"]
                wizard["report_date"] = report_date.isoformat()
                request.session[session_key] = wizard
                return redirect(f"{base_url}?mode=day&step=2")
        elif step == "2":
            form = HarvestStepFarmForm(request.POST, farm_queryset=farm_queryset)
            if form.is_valid():
                farm = form.cleaned_data["farm"]
                wizard["farm_id"] = farm.id if farm else None
                request.session[session_key] = wizard
                return redirect(f"{base_url}?mode=day&step=3")
        else:
            form = HarvestStepQuantityForm(request.POST)
            if form.is_valid():
                quantity = form.cleaned_data["quantity"]
                wizard["quantity"] = str(quantity)
                request.session[session_key] = wizard

                report_date_value = timezone.localdate()
                report_date = wizard.get("report_date")
                if report_date:
                    try:
                        report_date_value = date.fromisoformat(report_date)
                    except ValueError:
                        report_date_value = timezone.localdate()

                farm = None
                farm_id = wizard.get("farm_id")
                if farm_id:
                    farm = farm_queryset.filter(pk=farm_id).first()

                if farm:
                    HarvestReport.objects.create(
                        farm=farm,
                        report_date=report_date_value,
                        quantity=quantity,
                        unit="cajuelas",
                        created_by=request.user,
                    )

                request.session.pop(session_key, None)
                return redirect(f"{base_url}?mode=day")
    else:
        if step == "1":
            initial = {}
            report_date = wizard.get("report_date")
            if report_date:
                try:
                    initial["report_date"] = date.fromisoformat(report_date)
                except ValueError:
                    initial["report_date"] = timezone.localdate()
            else:
                initial["report_date"] = timezone.localdate()
            form = HarvestStepDateForm(initial=initial)
        elif step == "2":
            initial = {}
            farm_id = wizard.get("farm_id")
            if farm_id:
                initial["farm"] = farm_queryset.filter(pk=farm_id).first()
            form = HarvestStepFarmForm(initial=initial, farm_queryset=farm_queryset)
        else:
            initial = {}
            quantity = wizard.get("quantity")
            if quantity:
                initial["quantity"] = quantity
            form = HarvestStepQuantityForm(initial=initial)

    steps = [
        {"number": "1", "label": "Dia", "done": bool(wizard.get("report_date"))},
        {"number": "2", "label": "Finca", "done": bool(wizard.get("farm_id"))},
        {"number": "3", "label": "Cantidad", "done": bool(wizard.get("quantity"))},
    ]
    current_label = steps[int(step) - 1]["label"]

    summary_farm = None
    if wizard.get("farm_id"):
        summary_farm = farm_queryset.filter(pk=wizard.get("farm_id")).first()

    summary_date = None
    if wizard.get("report_date"):
        try:
            summary_date = date.fromisoformat(wizard.get("report_date"))
        except ValueError:
            summary_date = None

    summary_quantity = wizard.get("quantity")
    quantity_value = None
    if step == "3":
        quantity_value = form["quantity"].value()

    farms_geo = []
    if step == "2":
        farms_geo = list(
            farm_queryset.exclude(latitude__isnull=True, longitude__isnull=True).values(
                "id", "name", "latitude", "longitude"
            )
        )

    return render(
        request,
        "fincas/harvest_dashboard.html",
        {
            "title": "Cosecha",
            "mode": mode,
            "form": form,
            "step": step,
            "steps": steps,
            "current_label": current_label,
            "prev_step": str(int(step) - 1),
            "summary": {
                "report_date": summary_date,
                "farm": summary_farm,
                "quantity": summary_quantity,
            },
            "quantity_value": quantity_value,
            "farms_geo": farms_geo,
            "keep_farm_selection": bool(wizard.get("farm_id")),
            "chart_points": chart_points,
        },
    )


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
    if not _can_manage_farms(role):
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


@require_POST
@login_required
def task_delete(request, pk: int):
    role = get_user_role(request.user)
    if not _can_manage_tasks(role):
        return HttpResponseForbidden("No tienes permiso para eliminar tareas.")
    task = get_object_or_404(
        filter_tasks_for_user(Task.objects.select_related("farm"), request.user, role), pk=pk
    )
    task.delete()
    return redirect(request.POST.get("next", "task_week"))
