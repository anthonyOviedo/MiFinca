from django.db import migrations, models


def set_unit_cajuelas(apps, schema_editor):
    HarvestReport = apps.get_model("fincas", "HarvestReport")
    HarvestReport.objects.all().update(unit="cajuelas")


class Migration(migrations.Migration):
    dependencies = [
        ("fincas", "0008_harvest_report"),
    ]

    operations = [
        migrations.AlterField(
            model_name="harvestreport",
            name="unit",
            field=models.CharField(default="cajuelas", max_length=20),
        ),
        migrations.RunPython(set_unit_cajuelas, migrations.RunPython.noop),
    ]
