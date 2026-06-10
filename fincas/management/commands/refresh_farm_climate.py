"""Refresca el histórico climático (Open-Meteo Archive) y el forecast 7d de las fincas.

Uso típico (cron nocturno):
    python manage.py refresh_farm_climate --all --years 5

Para una sola finca:
    python manage.py refresh_farm_climate --farm-id 11
"""

from __future__ import annotations

import time

from django.core.management.base import BaseCommand

from fincas import climate as climate_service
from fincas.models import Farm


class Command(BaseCommand):
    help = "Refresca el histórico climático y el forecast 7d desde Open-Meteo."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--all", action="store_true", help="Refrescar todas las fincas con lat/lng.")
        parser.add_argument("--farm-id", type=int, help="ID de una finca específica.")
        parser.add_argument("--years", type=int, default=10, help="Años de histórico a traer (1-30).")
        parser.add_argument("--skip-fresh", action="store_true", help="Saltar fincas con histórico fresco (<30 días).")
        parser.add_argument("--sleep", type=float, default=0.5, help="Segundos de pausa entre fincas para no abusar de la API.")

    def handle(self, *args, **opts) -> None:
        if opts["farm_id"]:
            farms = Farm.objects.filter(pk=opts["farm_id"])
        elif opts["all"]:
            farms = Farm.objects.filter(latitude__isnull=False, longitude__isnull=False)
        else:
            self.stderr.write("Usa --all o --farm-id <id>.")
            return

        years = max(1, min(30, opts["years"]))
        skip_fresh = opts["skip_fresh"]
        pause = max(0.0, opts["sleep"])

        total = farms.count()
        if total == 0:
            self.stdout.write("Sin fincas para procesar.")
            return

        self.stdout.write(f"Procesando {total} finca(s), {years} año(s) histórico.")
        ok = 0
        skipped = 0
        failed = 0
        for i, farm in enumerate(farms, start=1):
            label = f"[{i}/{total}] {farm.name} (id={farm.id})"
            if skip_fresh and not climate_service.is_history_stale(farm):
                self.stdout.write(f"{label} — fresco, skip")
                skipped += 1
                continue
            try:
                months = climate_service.refresh_farm_climate_history(farm, years=years)
                tail = climate_service.refresh_forecast_tail(farm, days=7)
                self.stdout.write(self.style.SUCCESS(f"{label} — {months} meses + {tail} días forecast"))
                ok += 1
            except Exception as exc:  # noqa: BLE001
                self.stderr.write(self.style.ERROR(f"{label} — error: {exc}"))
                failed += 1
            if pause and i < total:
                time.sleep(pause)

        self.stdout.write(
            self.style.SUCCESS(
                f"Listo. OK={ok}, skipped={skipped}, failed={failed}, total={total}"
            )
        )
