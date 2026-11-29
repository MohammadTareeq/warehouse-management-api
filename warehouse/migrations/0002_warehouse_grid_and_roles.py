from django.db import migrations


def create_grid_and_roles(apps, schema_editor):
    Location = apps.get_model("warehouse", "Location")
    Group = apps.get_model("auth", "Group")
    database = schema_editor.connection.alias

    Location.objects.using(database).bulk_create(
        [Location(code=f"{column}{row}") for row in range(1, 6) for column in "ABCDE"],
        ignore_conflicts=True,
    )
    for role in ("admin", "auditor", "technician"):
        Group.objects.using(database).get_or_create(name=role)


class Migration(migrations.Migration):
    dependencies = [("warehouse", "0001_initial")]
    operations = [migrations.RunPython(create_grid_and_roles, migrations.RunPython.noop)]
