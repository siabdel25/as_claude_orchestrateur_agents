from pathlib import Path

import yaml
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from rest_framework.exceptions import ValidationError

from orchestrator.models import Agent, AIModel, Basket, Domain, DomainModel
from orchestrator.serializers import clean_templates


class Command(BaseCommand):
    help = "Importe des domaines métier depuis des fichiers YAML (défaut : backend/config/domains/)."

    def add_arguments(self, parser):
        parser.add_argument("folder", nargs="?", default=None)
        parser.add_argument("--if-empty", action="store_true", help="Ne rien faire si des domaines existent déjà")

    def handle(self, folder=None, if_empty=False, **_):
        if if_empty and Domain.objects.exists():
            self.stdout.write("Domaines déjà présents : import ignoré.")
            return
        folder = Path(folder or Path(settings.BASE_DIR) / "config" / "domains")
        if not folder.is_dir():
            raise CommandError(f"Dossier introuvable : {folder}")
        for f in sorted(folder.glob("*.y*ml")):
            data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            slug = str(data.get("slug") or f.stem)
            rules = {str(k): v for k, v in (data.get("rules") or {}).items()}
            bad = {k: v for k, v in rules.items() if v not in Basket.values}
            if bad:
                self.stderr.write(self.style.WARNING(f"Ignoré : {f.name} : paniers inconnus {bad}"))
                continue
            try:
                templates = clean_templates(data.get("templates") or [])
            except ValidationError as e:
                self.stderr.write(self.style.WARNING(f"Ignoré : {f.name} : modèles de mission invalides {e.detail}"))
                continue
            with transaction.atomic():
                domain, created = Domain.objects.update_or_create(
                    slug=slug,
                    defaults={
                        "name": data.get("name") or slug,
                        "description": (data.get("description") or "").strip(),
                        "cloud_allowed": bool(data.get("cloud_allowed", True)),
                        "rules": rules,
                        "templates": templates,
                        "source": str(f),
                    },
                )
                wanted = data.get("agents") or []
                found_agents = list(Agent.objects.filter(slug__in=wanted))
                domain.agents.set(found_agents)
                domain.preferred.all().delete()
                missing = []
                rank = 0
                for name in data.get("preferred") or []:
                    model = AIModel.objects.filter(name=name).first()
                    if model is None:
                        missing.append(name)
                        continue
                    DomainModel.objects.create(domain=domain, model=model, rank=rank)
                    rank += 1
            notes = []
            absent_agents = sorted(set(wanted) - {a.slug for a in found_agents})
            if absent_agents:
                notes.append(f"agents absents : {', '.join(absent_agents)} (lancez import_agents)")
            if missing:
                notes.append(f"modèles absents des paniers : {', '.join(missing)}")
            suffix = f" ({'; '.join(notes)})" if notes else ""
            self.stdout.write(
                f"{'+' if created else '~'} {slug} : {len(found_agents)} agent(s), {rank} modèle(s), "
                f"{len(templates)} modèle(s) de mission{suffix}"
            )
