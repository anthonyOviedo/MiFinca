from django.core.management.base import BaseCommand

from fincas.agronomy import sync_coffee_documents


class Command(BaseCommand):
    help = "Descarga y sincroniza la biblioteca oficial de cafe."

    def handle(self, *args, **options):
        documents = sync_coffee_documents()
        self.stdout.write(
            self.style.SUCCESS(
                f"Biblioteca de cafe sincronizada: {len(documents)} documento(s)."
            )
        )
