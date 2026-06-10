from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("fincas", "0025_plantscan"),
    ]

    operations = [
        migrations.AddField(
            model_name="farm",
            name="harvesters",
            field=models.ManyToManyField(
                blank=True,
                related_name="farms_as_harvester",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
