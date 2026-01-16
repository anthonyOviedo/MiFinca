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


def filter_farms_for_user(queryset: QuerySet, user: User, role: str | None) -> QuerySet:
    if role == Role.SUPER_ADMIN:
        return queryset
    organizations = get_user_organizations(user)
    if organizations.exists():
        return queryset.filter(organization__in=organizations)
    return queryset.none()


def filter_tasks_for_user(queryset: QuerySet, user: User, role: str | None) -> QuerySet:
    if role == Role.SUPER_ADMIN:
        return queryset
    organizations = get_user_organizations(user)
    if organizations.exists():
        return queryset.filter(farm__organization__in=organizations)
    return queryset.none()


def filter_reports_for_user(queryset: QuerySet, user: User, role: str | None) -> QuerySet:
    if role == Role.SUPER_ADMIN:
        return queryset
    organizations = get_user_organizations(user)
    if organizations.exists():
        return queryset.filter(farm__organization__in=organizations)
    return queryset.none()
