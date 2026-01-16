from django.db import migrations, models


def convert_tags_to_pairs(apps, schema_editor):
    Farm = apps.get_model("fincas", "Farm")
    Tag = apps.get_model("fincas", "Tag")
    FarmTag = apps.get_model("fincas", "FarmTag")

    for farm in Farm.objects.all():
        for tag in farm.tags.all():
            raw = (tag.name or "").strip()
            if not raw:
                continue
            if "=" in raw:
                key, value = raw.split("=", 1)
            elif ":" in raw:
                key, value = raw.split(":", 1)
            else:
                key, value = raw, ""
            key = key.strip()
            value = value.strip()
            if not key:
                continue
            FarmTag.objects.update_or_create(
                farm=farm,
                key=key,
                defaults={"value": value},
            )


def convert_pairs_to_tags(apps, schema_editor):
    Farm = apps.get_model("fincas", "Farm")
    Tag = apps.get_model("fincas", "Tag")
    FarmTag = apps.get_model("fincas", "FarmTag")

    for farm in Farm.objects.all():
        for pair in FarmTag.objects.filter(farm=farm):
            if pair.value:
                name = f"{pair.key}={pair.value}"
            else:
                name = pair.key
            tag, _ = Tag.objects.get_or_create(name=name)
            farm.tags.add(tag)


class Migration(migrations.Migration):

    dependencies = [
        ("fincas", "0006_farm_polygon"),
    ]

    operations = [
        migrations.CreateModel(
            name="FarmTag",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.CharField(max_length=40)),
                ("value", models.CharField(blank=True, max_length=120)),
                (
                    "farm",
                    models.ForeignKey(on_delete=models.deletion.CASCADE, related_name="tag_pairs", to="fincas.farm"),
                ),
            ],
            options={
                "ordering": ["key"],
                "unique_together": {("farm", "key")},
            },
        ),
        migrations.RunPython(convert_tags_to_pairs, convert_pairs_to_tags),
        migrations.RemoveField(
            model_name="farm",
            name="tags",
        ),
        migrations.DeleteModel(
            name="Tag",
        ),
    ]
