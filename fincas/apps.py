from django.apps import AppConfig


class FincasConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "fincas"

    def ready(self) -> None:
        from . import signals  # noqa: F401
