from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("fincas", "0037_plantcaremetric"),
    ]

    operations = [
        migrations.AddField(
            model_name="plantcaremetric",
            name="is_visible",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="croprecord",
            name="water_visible",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="croprecord",
            name="fertilizer_visible",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="croprecord",
            name="pruning_visible",
            field=models.BooleanField(default=True),
        ),
    ]
