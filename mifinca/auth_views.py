from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.forms import AuthenticationForm
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse


def _safe_next_path(next_value: str | None, fallback: str) -> str:
    candidate = (next_value or "").strip()
    if candidate.startswith("/") and not candidate.startswith("//"):
        return candidate
    return fallback


def _build_oidc_login_url(next_path: str) -> str:
    base_url = reverse("oidc_authentication_init")
    if next_path:
        return f"{base_url}?{urlencode({'next': next_path})}"
    return base_url


def login_view(request: HttpRequest) -> HttpResponse:
    next_path = _safe_next_path(
        request.POST.get("next") or request.GET.get("next"),
        settings.LOGIN_REDIRECT_URL,
    )
    if request.user.is_authenticated:
        return redirect(next_path)

    if request.GET.get("sso") == "1":
        return redirect(_build_oidc_login_url(next_path))

    form = AuthenticationForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        auth_login(request, form.get_user())
        return redirect(next_path)

    return render(
        request,
        "registration/login.html",
        {
            "form": form,
            "next": next_path,
            "oidc_login_url": _build_oidc_login_url(next_path),
        },
    )


def logout_view(request: HttpRequest) -> HttpResponse:
    profile = getattr(request.user, "profile", None)
    had_oidc_identity = bool(profile and profile.oidc_sub)
    auth_logout(request)
    if had_oidc_identity and settings.LOGOUT_REDIRECT_URL:
        return redirect(settings.LOGOUT_REDIRECT_URL)
    return redirect(reverse("login"))
