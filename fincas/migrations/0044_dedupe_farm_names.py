from django.db import migrations


def dedupe_farm_names(apps, schema_editor):
    Farm = apps.get_model("fincas", "Farm")
    used = set()
    for farm in Farm.objects.order_by("id"):
        base = (farm.name or "").strip()
        if base and base not in used:
            used.add(base)
            if base != farm.name:
                farm.name = base
                farm.save(update_fields=["name"])
            continue
        # Nombre duplicado: agrega sufijo numérico al final.
        n = 2
        while f"{base} {n}" in used:
            n += 1
        farm.name = f"{base} {n}"
        used.add(farm.name)
        farm.save(update_fields=["name"])


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("fincas", "0043_reorient_crop_areas"),
    ]

    operations = [
        migrations.RunPython(dedupe_farm_names, noop),
    ]
