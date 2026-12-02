"""Crée le premier administrateur depuis l'environnement (HARNESS_ADMIN_USER / HARNESS_ADMIN_PASSWORD), une seule fois.

Les missions sans propriétaire (créées avant l'authentification) lui sont attribuées.
"""
import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from orchestrator.models import Mission


class Command(BaseCommand):
    help = "Crée l'administrateur initial si aucun n'existe (variables HARNESS_ADMIN_USER et HARNESS_ADMIN_PASSWORD)."

    def handle(self, **_):
        User = get_user_model()
        admin = User.objects.filter(is_superuser=True).order_by("id").first()
        if admin is None:
            username = os.environ.get("HARNESS_ADMIN_USER", "").strip()
            password = os.environ.get("HARNESS_ADMIN_PASSWORD", "")
            if not username or not password:
                self.stdout.write(self.style.WARNING(
                    "Aucun administrateur : renseignez HARNESS_ADMIN_USER et HARNESS_ADMIN_PASSWORD dans .env "
                    "(ou `manage.py createsuperuser`)."
                ))
                return
            if len(password) < 12:
                self.stdout.write(self.style.ERROR("HARNESS_ADMIN_PASSWORD trop court (12 caractères minimum)."))
                return
            admin = User.objects.create_superuser(username=username, password=password, email="")
            self.stdout.write(self.style.SUCCESS(f"Administrateur « {username} » créé."))
        n = Mission.objects.filter(owner__isnull=True).update(owner=admin)
        if n:
            self.stdout.write(f"{n} mission(s) sans propriétaire attribuée(s) à {admin.get_username()}.")
