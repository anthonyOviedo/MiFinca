from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("fincas", "0004_remove_task_location"),
    ]

    operations = [
        migrations.CreateModel(
            name="Tag",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=60, unique=True)),
            ],
        ),
        migrations.AddField(
            model_name="farm",
            name="tags",
            field=models.ManyToManyField(blank=True, related_name="farms", to="fincas.tag"),
        ),
    ]
