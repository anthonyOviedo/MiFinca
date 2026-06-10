import os

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction

from fincas.models import Profile, Role


class Command(BaseCommand):
    help = "Garantiza que exista un admin local fijo para acceso de emergencia."

    def handle(self, *args, **options):
        username = os.environ.get("STATIC_ADMIN_USERNAME", "admin").strip() or "admin"
        password = os.environ.get("STATIC_ADMIN_PASSWORD", "").strip()

        if not password:
            self.stdout.write(
                self.style.WARNING(
                    "STATIC_ADMIN_PASSWORD no esta definido; se omite la provision del admin estatico."
                )
            )
            return

        email = os.environ.get("STATIC_ADMIN_EMAIL", "").strip()

        with transaction.atomic():
            user, _ = User.objects.get_or_create(username=username)
            user.is_staff = True
            user.is_superuser = True
            user.is_active = True
            if email:
                user.email = email
            user.set_password(password)
            user.save()

            profile, _ = Profile.objects.get_or_create(user=user)
            profile.role = Role.SUPER_ADMIN
            profile.save()

        self.stdout.write(
            self.style.SUCCESS(f"Admin estatico '{username}' asegurado con rol super-admin.")
        )
