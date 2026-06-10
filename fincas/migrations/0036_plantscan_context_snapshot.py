from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("fincas", "0035_plantscan_ai_tasks"),
    ]

    operations = [
        migrations.AddField(
            model_name="plantscan",
            name="context_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
