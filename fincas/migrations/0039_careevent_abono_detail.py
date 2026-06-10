from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("fincas", "0038_metric_visibility"),
    ]

    operations = [
        migrations.AddField(
            model_name="careevent",
            name="fertilizer_type",
            field=models.CharField(
                blank=True,
                choices=[("npk", "NPK"), ("organico", "Orgánico"), ("general", "General")],
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="careevent",
            name="npk_n",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="careevent",
            name="npk_p",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="careevent",
            name="npk_k",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="careevent",
            name="objective",
            field=models.CharField(blank=True, max_length=40),
        ),
    ]
