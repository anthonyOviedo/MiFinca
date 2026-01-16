import random
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from fincas.access import filter_farms_for_user
from fincas.models import Farm, HarvestReport
from fincas.roles import get_user_role


class Command(BaseCommand):
    help = "Genera reportes de cosecha falsos para el usuario minor."

    def add_arguments(self, parser):
        parser.add_argument("--years", type=int, default=5)
        parser.add_argument("--chance", type=float, default=0.45)
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--force", action="store_true")
        parser.add_argument("--clear", action="store_true")

    def handle(self, *args, **options):
        years = max(1, int(options["years"]))
        chance = max(0.0, min(1.0, float(options["chance"])))
        rng = random.Random(int(options["seed"]))

        user = User.objects.filter(username="minor").first()
        if not user:
            raise CommandError("No existe el usuario minor.")

        role = get_user_role(user)
        farms = list(filter_farms_for_user(Farm.objects.order_by("id"), user, role))
        if not farms:
            raise CommandError("Minor no tiene fincas asignadas para generar reportes.")

        end_date = timezone.localdate()
        start_date = end_date - timedelta(days=years * 365)

        existing = HarvestReport.objects.filter(
            created_by=user, report_date__range=(start_date, end_date)
        )
        if existing.exists():
            if options["clear"]:
                existing.delete()
            elif not options["force"]:
                raise CommandError(
                    "Ya existen reportes de minor en el rango. Usa --force o --clear."
                )

        reports = []
        farm_index = 0
        current = start_date
        while current <= end_date:
            is_weekday = current.weekday() < 5
            day_chance = chance + (0.1 if is_weekday else -0.15)
            if rng.random() < max(0.05, min(0.95, day_chance)):
                farm = farms[farm_index % len(farms)]
                farm_index += 1
                base = 550 if current.month in (11, 12, 1, 2) else 420
                quantity = int(rng.gauss(base, 180))
                quantity = max(0, min(2000, quantity))
                reports.append(
                    HarvestReport(
                        farm=farm,
                        report_date=current,
                        quantity=Decimal(quantity),
                        unit="cajuelas",
                        notes="Datos falsos para demo.",
                        created_by=user,
                    )
                )
            current += timedelta(days=1)

        if not reports:
            self.stdout.write(self.style.WARNING("No se generaron reportes con esos parametros."))
            return

        with transaction.atomic():
            HarvestReport.objects.bulk_create(reports, batch_size=500)

        self.stdout.write(
            self.style.SUCCESS(
                f"Reportes creados: {len(reports)} (desde {start_date} hasta {end_date})."
            )
        )
