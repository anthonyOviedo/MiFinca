"""Custom OIDC authentication backend for miFinca.

Extends OIDCAuthenticationBackend to:
- Look up users by the stable ``sub`` claim stored in Profile.oidc_sub
- Sync email / first_name / last_name on every login
- Fall back to the generic ``name`` claim when split names are unavailable
- Map Authentik group membership to Profile.role
- Sync organization membership from the ``organizations`` claim when present
"""

import hashlib
import json
import logging
import re

from requests import RequestException

from mozilla_django_oidc.auth import OIDCAuthenticationBackend

from fincas.models import Organization, Profile, Role

logger = logging.getLogger(__name__)

# Mapping from Authentik group name → Profile.role value
GROUP_ROLE_MAP: dict[str, str] = {
    "mifinca-super-admin": Role.SUPER_ADMIN,
    "mifinca-admin": Role.ADMIN,
    "mifinca-peon-admin": Role.PEON_ADMIN,
    "mifinca-cosechador": Role.COSECHADOR,
    "mifinca-peon": Role.PEON,
}

# Role priority: higher index = higher privilege.  Used to pick the best role
# when a user belongs to multiple groups.
ROLE_PRIORITY: list[str] = [
    Role.PEON,
    Role.COSECHADOR,
    Role.PEON_ADMIN,
    Role.ADMIN,
    Role.SUPER_ADMIN,
]


def _role_from_claims(claims: dict) -> str | None:
    """Return the highest-privilege role derived from the ``groups`` claim."""
    groups: list[str] = claims.get("groups", [])
    matched: list[str] = [
        GROUP_ROLE_MAP[g] for g in groups if g in GROUP_ROLE_MAP
    ]
    if not matched:
        return None
    # Sort by priority and return the highest one.
    matched.sort(key=lambda r: ROLE_PRIORITY.index(r) if r in ROLE_PRIORITY else -1)
    return matched[-1]


def _normalize_organization_name(value) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip())


def _organizations_from_claims(claims: dict) -> list[str] | None:
    """Extract normalized organization names from OIDC claims.

    Returns ``None`` when the claim is absent so existing memberships stay
    untouched, or an empty list when the claim is explicitly present but empty.
    """
    if "organizations" not in claims:
        return None

    raw_value = claims.get("organizations")
    if raw_value in (None, ""):
        return []

    items = raw_value
    if isinstance(raw_value, str):
        text = raw_value.strip()
        if not text:
            return []
        if text.startswith("["):
            try:
                items = json.loads(text)
            except json.JSONDecodeError:
                items = [chunk.strip() for chunk in text.split(",")]
        else:
            items = [chunk.strip() for chunk in text.split(",")]

    if not isinstance(items, (list, tuple, set)):
        items = [items]

    normalized: list[str] = []
    for item in items:
        candidate = item
        if isinstance(item, dict):
            candidate = (
                item.get("name")
                or item.get("display_name")
                or item.get("slug")
                or item.get("id")
                or ""
            )
        name = _normalize_organization_name(candidate)
        if name and name not in normalized:
            normalized.append(name)
    return normalized


class MiFincaOIDCBackend(OIDCAuthenticationBackend):
    """OIDC backend that stores the sub claim and keeps Profile in sync."""

    def _build_username(self, claims: dict) -> str:
        """Generate a deterministic local username even when email is absent."""
        raw_value = (
            claims.get("preferred_username")
            or claims.get("email")
            or claims.get("name")
            or claims.get("sub")
            or "oidc-user"
        )
        text = str(raw_value).strip()
        if "@" in text:
            text = text.split("@", 1)[0]
        normalized = re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("._-")
        if not normalized:
            normalized = "oidc-user"

        stable_source = str(claims.get("sub") or claims.get("email") or raw_value)
        suffix = hashlib.sha1(stable_source.encode("utf-8")).hexdigest()[:10]
        max_base_length = 150 - len(suffix) - 1
        base = normalized[:max_base_length] or "oidc-user"
        return f"{base}-{suffix}"

    # ------------------------------------------------------------------
    # Override the user lookup to use sub → Profile.oidc_sub first
    # ------------------------------------------------------------------

    def filter_users_by_claims(self, claims: dict):
        """Prefer sub-based lookup; fall back to email only as a last resort."""
        sub = claims.get("sub")
        if sub:
            try:
                profile = Profile.objects.select_related("user").get(oidc_sub=sub)
                return self.UserModel.objects.filter(pk=profile.user_id)
            except Profile.DoesNotExist:
                pass

        # Fall back to email lookup (initial login before sub is stored).
        email = claims.get("email", "")
        if email:
            return self.UserModel.objects.filter(
                **{self.get_settings("OIDC_EMAIL_FIELD", "email"): email}
            )

        username = self._build_username(claims)
        return self.UserModel.objects.filter(username=username)

    def verify_claims(self, claims: dict) -> bool:
        """Accept providers that only expose `sub` in the ID token."""
        return bool(claims.get("sub") or claims.get("email"))

    def get_userinfo(self, access_token, id_token, payload):
        """Prefer userinfo, but gracefully fall back to verified ID token claims."""
        try:
            return super().get_userinfo(access_token, id_token, payload)
        except RequestException as exc:
            logger.warning("OIDC userinfo request failed, falling back to id_token claims: %s", exc)
            return dict(payload or {})

    # ------------------------------------------------------------------
    # User creation
    # ------------------------------------------------------------------

    def create_user(self, claims: dict):
        email = claims.get("email") or ""
        username = self._build_username(claims)
        user, _ = self.UserModel.objects.get_or_create(
            username=username,
            defaults={"email": email},
        )
        self._sync_user(user, claims, created=True)
        return user

    # ------------------------------------------------------------------
    # User update (called on every successful login)
    # ------------------------------------------------------------------

    def update_user(self, user, claims: dict):
        user = super().update_user(user, claims)
        self._sync_user(user, claims, created=False)
        return user

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _sync_user(self, user, claims: dict, *, created: bool) -> None:
        """Sync User fields and Profile from OIDC claims."""
        # --- User model fields ---
        dirty_fields: list[str] = []

        email = claims.get("email", "")
        if email and user.email != email:
            user.email = email
            dirty_fields.append("email")

        given_name = claims.get("given_name", "")
        family_name = claims.get("family_name", "")
        display_name = str(claims.get("name", "") or "").strip()

        if given_name and user.first_name != given_name:
            user.first_name = given_name
            dirty_fields.append("first_name")

        if family_name and user.last_name != family_name:
            user.last_name = family_name
            dirty_fields.append("last_name")

        if display_name and not given_name and not family_name:
            current_display_name = user.get_full_name().strip()
            if current_display_name != display_name or user.last_name:
                user.first_name = display_name
                user.last_name = ""
                dirty_fields.extend(["first_name", "last_name"])

        if dirty_fields:
            user.save(update_fields=sorted(set(dirty_fields)))

        # --- Profile ---
        profile, _ = Profile.objects.get_or_create(user=user)

        dirty_profile = False

        sub = claims.get("sub", "")
        if sub and profile.oidc_sub != sub:
            profile.oidc_sub = sub
            dirty_profile = True

        role = _role_from_claims(claims)
        if role and profile.role != role:
            profile.role = role
            dirty_profile = True

        organization_names = _organizations_from_claims(claims)
        if organization_names is not None:
            organizations = [
                Organization.objects.get_or_create(name=name)[0]
                for name in organization_names
            ]
            current_ids = set(profile.organizations.values_list("id", flat=True))
            incoming_ids = {organization.id for organization in organizations}
            if current_ids != incoming_ids:
                profile.organizations.set(organizations)

        if dirty_profile:
            profile.save(update_fields=["oidc_sub", "role"])

        if created:
            logger.info(
                "OIDC: created user %s (sub=%s, role=%s)",
                user.username,
                sub,
                profile.role,
            )
        else:
            logger.debug(
                "OIDC: synced user %s (sub=%s, role=%s)",
                user.username,
                sub,
                profile.role,
            )
