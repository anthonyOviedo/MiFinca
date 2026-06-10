import re

from django import template

register = template.Library()


@register.filter
def get_field(form, field_name):
    return form[field_name]

_AUTO_OIDC_USERNAME_RE = re.compile(r"^[a-f0-9]{24,}-[a-f0-9]{10}$")


def _email_label(email: str) -> str:
    local_part = email.split("@", 1)[0].strip()
    return local_part or email.strip()


@register.filter
def user_display_name(user) -> str:
    """Prefer human-friendly identity fields over opaque local usernames."""
    if not getattr(user, "is_authenticated", False):
        return ""

    full_name = user.get_full_name().strip()
    if full_name:
        return full_name

    email = str(getattr(user, "email", "") or "").strip()
    if email:
        return _email_label(email)

    username = str(getattr(user, "username", "") or "").strip()
    if _AUTO_OIDC_USERNAME_RE.match(username):
        return "Usuario MiFinca"
    return username


@register.filter
def user_avatar_url(user) -> str:
    """Return the profile avatar URL when available."""
    if not getattr(user, "is_authenticated", False):
        return ""

    profile = getattr(user, "profile", None)
    avatar = getattr(profile, "avatar", None)
    return _file_url_if_exists(avatar)


def _file_url_if_exists(file_field) -> str:
    """Return a file URL only when the storage backend can still resolve it."""
    if not file_field:
        return ""

    file_name = str(getattr(file_field, "name", "") or "").strip()
    if not file_name:
        return ""

    storage = getattr(file_field, "storage", None)
    if storage is not None:
        try:
            if not storage.exists(file_name):
                return ""
        except Exception:
            return ""

    try:
        return file_field.url
    except ValueError:
        return ""


@register.filter
def file_url_if_exists(file_field) -> str:
    """Template filter wrapper for safely rendering stored file URLs."""
    return _file_url_if_exists(file_field)


@register.simple_tag(takes_context=True)
def nav_active(context, *view_names):
    """Return 'is-active' if the current view matches any of the given names."""
    current = ""
    match = context.get("request")
    if match and hasattr(match, "resolver_match") and match.resolver_match:
        current = match.resolver_match.url_name or ""
    return "is-active" if current in view_names else ""
