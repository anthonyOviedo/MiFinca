"""MiFinca URL configuration."""
from django.conf import settings
from django.contrib import admin
from django.contrib.auth.decorators import login_required
from django.urls import include, path, re_path
from django.views.static import serve as static_serve

from . import auth_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("oidc/", include("mozilla_django_oidc.urls")),
    path("accounts/login/", auth_views.login_view, name="login"),
    path("accounts/logout/", auth_views.logout_view, name="logout"),
    path("", include("fincas.urls")),
]

urlpatterns += [
    re_path(
        r"^media/(?P<path>.*)$",
        login_required(static_serve),
        {"document_root": settings.MEDIA_ROOT},
    ),
]
