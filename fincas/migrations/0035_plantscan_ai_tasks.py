from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("fincas", "0034_croprecord_marker_icon"),
    ]

    operations = [
        migrations.AddField(
            model_name="plantscan",
            name="ai_tasks",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
