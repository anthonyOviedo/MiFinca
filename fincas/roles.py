from typing import Iterable

from django.contrib.auth.models import User

from .models import Role


def get_user_role(user: User | None) -> str | None:
    if not user or not user.is_authenticated:
        return None
    if getattr(user, "is_superuser", False):
        return Role.SUPER_ADMIN
    profile = getattr(user, "profile", None)
    if profile:
        return profile.role
    return Role.PEON


def has_role(user: User | None, roles: Iterable[str]) -> bool:
    role = get_user_role(user)
    return role in roles
