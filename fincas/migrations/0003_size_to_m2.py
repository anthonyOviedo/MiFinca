from decimal import Decimal

from django.db import migrations


def convert_size_to_m2(apps, schema_editor):
    Farm = apps.get_model("fincas", "Farm")
    factor = Decimal("10000")
    for farm in Farm.objects.exclude(size__isnull=True):
        farm.size = farm.size * factor
        farm.save(update_fields=["size"])


def revert_size_to_ha(apps, schema_editor):
    Farm = apps.get_model("fincas", "Farm")
    factor = Decimal("10000")
    for farm in Farm.objects.exclude(size__isnull=True):
        farm.size = farm.size / factor
        farm.save(update_fields=["size"])


class Migration(migrations.Migration):

    dependencies = [
        ("fincas", "0002_farm_geodata"),
    ]

    operations = [
        migrations.RunPython(convert_size_to_m2, revert_size_to_ha),
    ]
