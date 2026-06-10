from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("fincas", "0036_plantscan_context_snapshot"),
    ]

    operations = [
        migrations.CreateModel(
            name="PlantCareMetric",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("slug", models.CharField(max_length=60)),
                ("name", models.CharField(max_length=80)),
                ("icon_path", models.CharField(max_length=200)),
                ("frequency_days", models.PositiveSmallIntegerField(default=30)),
                ("last_event_date", models.DateField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("record", models.ForeignKey(on_delete=models.deletion.CASCADE, related_name="care_metrics", to="fincas.croprecord")),
            ],
            options={"ordering": ["created_at", "id"]},
        ),
    ]
