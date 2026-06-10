from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("fincas", "0033_farmweatherforecast_sunshine_hours"),
    ]

    operations = [
        migrations.AddField(
            model_name="croprecord",
            name="marker_icon",
            field=models.CharField(blank=True, max_length=40),
        ),
    ]
