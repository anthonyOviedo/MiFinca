from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("fincas", "0010_task_comment"),
    ]

    operations = [
        migrations.AddField(
            model_name="taskcomment",
            name="attachment",
            field=models.FileField(blank=True, null=True, upload_to="task_comments/"),
        ),
    ]
