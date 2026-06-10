from typing import Iterable

from django.contrib.auth.models import User

from .models import Role

MANAGE_ROLES: tuple[str, ...] = (Role.ADMIN, Role.PEON_ADMIN, Role.SUPER_ADMIN)
MOVE_TASK_ROLES: tuple[str, ...] = (
    Role.ADMIN,
    Role.PEON_ADMIN,
    Role.COSECHADOR,
    Role.SUPER_ADMIN,
)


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


def can_manage(role: str | None) -> bool:
    return role in MANAGE_ROLES


def can_move_tasks(role: str | None) -> bool:
    return role in MOVE_TASK_ROLES
