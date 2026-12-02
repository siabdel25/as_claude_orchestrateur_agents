from django.core.management.base import BaseCommand

from orchestrator import routing_config
from orchestrator.models import AIModel


class Command(BaseCommand):
    help = "Synchronise les paniers depuis config/routing.yaml (ou y écrit ceux de la base si la section manque)."

    def handle(self, **_):
        routing_config.reset_cache()
        cfg = routing_config.read()  # synchronise la base si le fichier contient `baskets`
        if cfg["baskets"] is None:
            routing_config.export_models()
            self.stdout.write(f"Section baskets absente : paniers de la base écrits dans {routing_config.path()}.")
        active = AIModel.objects.filter(active=True).count()
        self.stdout.write(self.style.SUCCESS(f"{active} modèle(s) actif(s), {AIModel.objects.count()} au total."))
