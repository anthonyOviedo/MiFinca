from django.db import migrations


def reorient(apps, schema_editor):
    # Usa el modelo concreto para reusar recompute_area (rectángulo orientado).
    from fincas.models import CropRecord

    for rec in CropRecord.objects.filter(category="cultivo"):
        if rec.points.exists():
            rec.recompute_area()


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("fincas", "0042_clear_non_cultivo_areas"),
    ]

    operations = [
        migrations.RunPython(reorient, noop),
    ]
