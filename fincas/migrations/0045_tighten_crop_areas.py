from django.db import migrations


def retighten(apps, schema_editor):
    from fincas.models import CropRecord

    for rec in CropRecord.objects.filter(category="cultivo"):
        if rec.points.exists():
            rec.recompute_area()


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("fincas", "0044_dedupe_farm_names"),
    ]

    operations = [
        migrations.RunPython(retighten, noop),
    ]
