"""Default roles and the default permission matrix (same as the Settings screen)."""

from django.db import migrations

from apps.accounts.constants import DEFAULT_PERMISSIONS, DEFAULT_ROLES


def seed(apps, schema_editor):
    Role = apps.get_model("accounts", "Role")
    RolePermission = apps.get_model("accounts", "RolePermission")
    for code, name_en, name_km in DEFAULT_ROLES:
        role, _ = Role.objects.get_or_create(
            code=code, defaults={"name_en": name_en, "name_km": name_km, "is_system": True}
        )
        for module, level in DEFAULT_PERMISSIONS[code].items():
            RolePermission.objects.get_or_create(role=role, module=module,
                                                 defaults={"level": level})


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
