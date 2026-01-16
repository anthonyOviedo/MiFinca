from .access import filter_farms_for_user, get_user_organizations
from .models import Farm, Role
from .roles import get_user_role


def role_context(request):
    role = get_user_role(request.user)
    organizations = get_user_organizations(request.user)
    task_farms = []
    if request.user.is_authenticated and role in (Role.ADMIN, Role.PEON_ADMIN, Role.SUPER_ADMIN):
        task_farms = filter_farms_for_user(Farm.objects.order_by("name"), request.user, role)
    return {
        "user_role": role,
        "organizations": organizations,
        "can_manage_farms": role in (Role.ADMIN, Role.PEON_ADMIN, Role.SUPER_ADMIN),
        "can_manage_tasks": role in (Role.ADMIN, Role.PEON_ADMIN, Role.SUPER_ADMIN),
        "can_move_tasks": role in (Role.ADMIN, Role.PEON_ADMIN, Role.COSECHADOR, Role.SUPER_ADMIN),
        "is_admin": role in (Role.ADMIN, Role.SUPER_ADMIN),
        "is_super_admin": role == Role.SUPER_ADMIN,
        "task_farms": task_farms,
    }
