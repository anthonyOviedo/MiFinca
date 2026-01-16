from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("fincas", "0005_farm_tags"),
    ]

    operations = [
        migrations.AddField(
            model_name="farm",
            name="area_polygon",
            field=models.JSONField(blank=True, null=True),
        ),
    ]
