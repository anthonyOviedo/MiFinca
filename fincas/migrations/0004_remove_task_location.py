from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("fincas", "0003_size_to_m2"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="task",
            name="location",
        ),
    ]
