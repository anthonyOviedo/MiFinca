from django.contrib.auth.models import User
from django.db.models import QuerySet

from .models import Organization, Role


def get_user_organizations(user: User | None):
    if not user or not user.is_authenticated:
        return Organization.objects.none()
    profile = getattr(user, "profile", None)
    if not profile:
        return Organization.objects.none()
    return profile.organizations.all()


def _has_orgs(orgs) -> bool:
    if hasattr(orgs, "exists"):
        return orgs.exists()
    return bool(orgs)


def _filter_by_orgs(
    queryset: QuerySet,
    user: User,
    role: str | None,
    organizations,
    *,
    field: str,
) -> QuerySet:
    if role == Role.SUPER_ADMIN:
        return queryset
    orgs = organizations if organizations is not None else get_user_organizations(user)
    if _has_orgs(orgs):
        return queryset.filter(**{f"{field}__in": orgs})
    return queryset.none()


def filter_farms_for_user(queryset: QuerySet, user: User, role: str | None, *, organizations=None) -> QuerySet:
    return _filter_by_orgs(queryset, user, role, organizations, field="organization")


def filter_tasks_for_user(queryset: QuerySet, user: User, role: str | None, *, organizations=None) -> QuerySet:
    return _filter_by_orgs(queryset, user, role, organizations, field="farm__organization")


def filter_reports_for_user(queryset: QuerySet, user: User, role: str | None, *, organizations=None) -> QuerySet:
    return _filter_by_orgs(queryset, user, role, organizations, field="farm__organization")
