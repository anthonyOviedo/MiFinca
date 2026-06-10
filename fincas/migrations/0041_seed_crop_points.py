from django.db import migrations


DEFAULT_AREA_COLOR = "#4caf50"
PAD = 0.00004


def seed_points(apps, schema_editor):
    CropRecord = apps.get_model("fincas", "CropRecord")
    CropPoint = apps.get_model("fincas", "CropPoint")
    for rec in CropRecord.objects.all():
        changed = []
        if not rec.area_color:
            rec.area_color = DEFAULT_AREA_COLOR
            changed.append("area_color")
        has_points = rec.points.exists()
        if not has_points and rec.latitude is not None and rec.longitude is not None:
            CropPoint.objects.create(
                record=rec,
                latitude=rec.latitude,
                longitude=rec.longitude,
                source="manual",
            )
            lat = float(rec.latitude)
            lon = float(rec.longitude)
            rec.area_geojson = {
                "type": "Polygon",
                "coordinates": [[
                    [lon - PAD, lat - PAD],
                    [lon + PAD, lat - PAD],
                    [lon + PAD, lat + PAD],
                    [lon - PAD, lat + PAD],
                    [lon - PAD, lat - PAD],
                ]],
            }
            changed.append("area_geojson")
        if changed:
            rec.save(update_fields=changed)


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("fincas", "0040_croprecord_area_color_croprecord_area_geojson_and_more"),
    ]

    operations = [
        migrations.RunPython(seed_points, noop),
    ]
