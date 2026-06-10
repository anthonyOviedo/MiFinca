import os

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction

from fincas.models import Profile, Role, TaskStatus


class Command(BaseCommand):
    help = "Crea usuarios demo y estados iniciales del tablero."

    def handle(self, *args, **options):
        force_demo_passwords = os.environ.get("SEED_FORCE_PASSWORDS", "1").strip().lower() not in {
            "0",
            "false",
            "no",
        }
        statuses = [
            ("Pendiente", 1, "#d9a441"),
            ("En progreso", 2, "#4f7a6c"),
            ("En revision", 3, "#c06c46"),
            ("Listo", 4, "#2f4a3a"),
        ]
        users = [
            ("demo_user", "demo_password", Role.ADMIN, False, False),
            ("minor", "minor", Role.ADMIN, True, False),
            ("esteban", "esteban", Role.PEON_ADMIN, False, False),
            ("oneida", "oneida", Role.COSECHADOR, False, False),
            ("juan", "juan", Role.PEON, False, False),
        ]

        with transaction.atomic():
            for name, order, color in statuses:
                TaskStatus.objects.get_or_create(
                    name=name, defaults={"order": order, "color": color}
                )

            for username, password, role, is_staff, is_superuser in users:
                user, created = User.objects.get_or_create(
                    username=username,
                    defaults={"is_staff": is_staff, "is_superuser": is_superuser},
                )
                if created or force_demo_passwords:
                    user.set_password(password)
                updated = False
                if user.is_staff != is_staff:
                    user.is_staff = is_staff
                    updated = True
                if user.is_superuser != is_superuser:
                    user.is_superuser = is_superuser
                    updated = True
                if not user.is_active:
                    user.is_active = True
                    updated = True
                if created or force_demo_passwords:
                    updated = True
                if updated:
                    user.save()

                profile, _ = Profile.objects.get_or_create(user=user)
                profile.role = role
                profile.save()

        self.stdout.write(self.style.SUCCESS("Usuarios y estados creados."))
