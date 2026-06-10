from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("fincas", "0023_farmaerialmap"),
    ]

    operations = [
        migrations.AddField(
            model_name="farmaerialmap",
            name="processing_log",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="farmaerialmap",
            name="processing_progress",
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="farmaerialmap",
            name="processing_stage",
            field=models.CharField(blank=True, max_length=120),
        ),
    ]
