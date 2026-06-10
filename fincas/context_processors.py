from django.contrib.auth.models import User

from .access import filter_farms_for_user, get_user_organizations
from .models import Farm, Role
from .roles import can_manage, can_move_tasks, get_user_role


def role_context(request):
    if not request.user.is_authenticated:
        return {}
    role = get_user_role(request.user)
    organizations = get_user_organizations(request.user)
    manages = can_manage(role)
    task_farms = []
    task_users = []
    if manages:
        task_farms = filter_farms_for_user(
            Farm.objects.order_by("name"), request.user, role, organizations=organizations,
        )
        org_ids = [o.id for o in organizations]
        task_users = (
            User.objects.filter(profile__organizations__in=org_ids)
            .select_related("profile")
            .order_by("first_name", "username")
            .distinct()
        )
    return {
        "user_role": role,
        "organizations": organizations,
        "can_manage_farms": manages,
        "can_manage_tasks": manages,
        "can_move_tasks": can_move_tasks(role),
        "is_admin": role in (Role.ADMIN, Role.SUPER_ADMIN),
        "is_super_admin": role == Role.SUPER_ADMIN,
        "task_farms": task_farms,
        "task_users": task_users,
    }
