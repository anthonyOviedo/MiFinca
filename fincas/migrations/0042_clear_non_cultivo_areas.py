from django.db import migrations


def clear_non_cultivo_areas(apps, schema_editor):
    CropRecord = apps.get_model("fincas", "CropRecord")
    # Árboles y plantas únicas no tienen área de cultivo (subcuadro).
    CropRecord.objects.exclude(category="cultivo").update(area_geojson=None)


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("fincas", "0041_seed_crop_points"),
    ]

    operations = [
        migrations.RunPython(clear_non_cultivo_areas, noop),
    ]
