from django.core.management.base import BaseCommand

from orchestrator.models import AIModel
from orchestrator.seed import DEFAULT_MODELS


class Command(BaseCommand):
    help = "Crée les modèles de départ des trois paniers (sans écraser les modèles existants, sauf --force)."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Réécrit coûts, priorité et état des modèles existants")

    def handle(self, force=False, **_):
        created = 0
        for data in DEFAULT_MODELS:
            data = dict(data)
            name = data.pop("name")
            if force:
                _, was_created = AIModel.objects.update_or_create(name=name, defaults=data)
            else:
                _, was_created = AIModel.objects.get_or_create(name=name, defaults=data)
            created += was_created
        self.stdout.write(self.style.SUCCESS(f"{created} modèle(s) créé(s), {AIModel.objects.count()} au total."))
