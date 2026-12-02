"""Missions créées avant l'authentification : attribuées au premier administrateur (s'il existe déjà)."""
from django.conf import settings
from django.db import migrations


def assign(apps, schema_editor):
    app_label, model_name = settings.AUTH_USER_MODEL.split(".")
    User = apps.get_model(app_label, model_name)
    Mission = apps.get_model("orchestrator", "Mission")
    admin = User.objects.filter(is_superuser=True).order_by("id").first()
    if admin is not None:
        Mission.objects.filter(owner__isnull=True).update(owner=admin)


class Migration(migrations.Migration):
    dependencies = [("orchestrator", "0007_mission_owner"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [migrations.RunPython(assign, migrations.RunPython.noop)]
