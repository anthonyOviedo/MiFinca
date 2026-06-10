"""Django settings for MiFinca."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------
# Security — all three values must be supplied via environment variables.
# The application refuses to start if they are missing or left at defaults.
# ---------------------------------------------------------------------------

_SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
_INSECURE_DEFAULTS = {"", "dev-secret-key-change-me"}
if _SECRET_KEY in _INSECURE_DEFAULTS:
    raise RuntimeError(
        "DJANGO_SECRET_KEY environment variable is not set or is still the "
        "insecure default. Set a strong random value before starting the server."
    )
SECRET_KEY = _SECRET_KEY

_DEBUG_ENV = os.environ.get("DJANGO_DEBUG", "")
if _DEBUG_ENV == "":
    raise RuntimeError(
        "DJANGO_DEBUG environment variable is not set. "
        "Set it to 'false' for production or 'true' only for local development."
    )
DEBUG = _DEBUG_ENV.strip().lower() in {"1", "true", "yes"}

_ALLOWED_HOSTS_ENV = os.environ.get("DJANGO_ALLOWED_HOSTS", "")
if not _ALLOWED_HOSTS_ENV:
    raise RuntimeError(
        "DJANGO_ALLOWED_HOSTS environment variable is not set. "
        "Set it to a comma-separated list of allowed hostnames (e.g. 'mifinca.milocalhost.work')."
    )
ALLOWED_HOSTS: list[str] = [h.strip() for h in _ALLOWED_HOSTS_ENV.split(",") if h.strip()]

# ---------------------------------------------------------------------------
# HTTPS / cookie security — enforced when not in DEBUG mode.
# ---------------------------------------------------------------------------
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True

# ngrok/proxy support for CSRF origin checks.
_CSRF_TRUSTED_ORIGINS_DEFAULT = (
    "https://*.milocalhost.work,http://*.milocalhost.work"
)
if DEBUG:
    _CSRF_TRUSTED_ORIGINS_DEFAULT += (
        ",https://*.ngrok-free.app,https://*.ngrok.io"
        ",http://*.ngrok-free.app,http://*.ngrok.io"
    )
CSRF_TRUSTED_ORIGINS: list[str] = [
    origin.strip()
    for origin in os.environ.get(
        "CSRF_TRUSTED_ORIGINS", _CSRF_TRUSTED_ORIGINS_DEFAULT
    ).split(",")
    if origin.strip()
]
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "mozilla_django_oidc",
    "fincas.apps.FincasConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "mozilla_django_oidc.middleware.SessionRefresh",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "mifinca.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "fincas.context_processors.role_context",
            ],
        },
    }
]

WSGI_APPLICATION = "mifinca.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.getenv("SQLITE_PATH", str(BASE_DIR / "db.sqlite3")),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LANGUAGE_CODE = "es"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
_MB = 1024 * 1024

# Aerial map uploads (drone videos) can be large, but the public deployment
# sits behind Cloudflare, whose request-body limit is lower than our internal
# processing cap on lower-tier plans.
AERIAL_VIDEO_MAX_BYTES = int(
    os.environ.get("AERIAL_VIDEO_MAX_BYTES", str(250 * 1024 * 1024))
)  # 250 MB hard cap for processing/stored videos.
AERIAL_UPLOAD_MAX_BYTES = min(
    AERIAL_VIDEO_MAX_BYTES,
    int(
        os.environ.get(
            "AERIAL_UPLOAD_MAX_BYTES",
            str(100 * 1024 * 1024),
        )
    ),
)  # Effective web-upload cap shown in the UI and enforced by Django.
AERIAL_UPLOAD_CHUNK_BYTES = max(
    1,
    min(
        AERIAL_UPLOAD_MAX_BYTES,
        int(os.environ.get("AERIAL_UPLOAD_CHUNK_BYTES", str(24 * _MB))),
    ),
)
AERIAL_SERVER_COMPRESS_MAX_WIDTH = int(
    os.environ.get("AERIAL_SERVER_COMPRESS_MAX_WIDTH", "1280")
)
AERIAL_SERVER_COMPRESS_CRF = int(
    os.environ.get("AERIAL_SERVER_COMPRESS_CRF", "28")
)
AERIAL_STITCH_TIMEOUT_SECONDS = int(
    os.environ.get("AERIAL_STITCH_TIMEOUT_SECONDS", "120")
)
AERIAL_PROCESSING_STALE_SECONDS = int(
    os.environ.get("AERIAL_PROCESSING_STALE_SECONDS", str(20 * 60))
)
AERIAL_UPLOAD_SESSION_STALE_SECONDS = int(
    os.environ.get("AERIAL_UPLOAD_SESSION_STALE_SECONDS", str(12 * 60 * 60))
)
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024  # Larger files stream to temp storage.
DATA_UPLOAD_MAX_MEMORY_SIZE = (
    AERIAL_UPLOAD_MAX_BYTES + 5 * 1024 * 1024
)  # Allow multipart parsing up to the public upload cap plus form overhead.

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Authentication backends
# ---------------------------------------------------------------------------
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "mifinca.oidc_backend.MiFincaOIDCBackend",
]

# ---------------------------------------------------------------------------
# Login / logout redirects
# ---------------------------------------------------------------------------
LOGIN_URL = "/accounts/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "https://auth.milocalhost.work/application/o/mifinca/end-session/"

# ---------------------------------------------------------------------------
# OIDC (mozilla-django-oidc) — all values supplied via environment variables.
# ---------------------------------------------------------------------------
OIDC_RP_CLIENT_ID = os.environ.get("OIDC_RP_CLIENT_ID", "")
OIDC_RP_CLIENT_SECRET = os.environ.get("OIDC_RP_CLIENT_SECRET", "")
OIDC_OP_JWKS_ENDPOINT = os.environ.get(
    "OIDC_OP_JWKS_ENDPOINT",
    "https://auth.milocalhost.work/application/o/mifinca/jwks/",
)
OIDC_OP_AUTHORIZATION_ENDPOINT = os.environ.get(
    "OIDC_OP_AUTHORIZATION_ENDPOINT",
    "https://auth.milocalhost.work/application/o/authorize/",
)
OIDC_OP_TOKEN_ENDPOINT = os.environ.get(
    "OIDC_OP_TOKEN_ENDPOINT",
    "https://auth.milocalhost.work/application/o/token/",
)
OIDC_OP_USER_ENDPOINT = os.environ.get(
    "OIDC_OP_USER_ENDPOINT",
    "https://auth.milocalhost.work/application/o/userinfo/",
)
OIDC_RP_SCOPES = os.environ.get(
    "OIDC_RP_SCOPES",
    "openid profile email groups organizations",
)
OIDC_RP_SIGN_ALGO = "RS256"
OIDC_AUTHENTICATION_CALLBACK_URL = "oidc_authentication_callback"
OIDC_BACKEND_CLASS = "mifinca.oidc_backend.MiFincaOIDCBackend"
