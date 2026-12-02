from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from orchestrator.agents import AgentFileError, parse_agent_file, resolve_model
from orchestrator.models import Agent


class Command(BaseCommand):
    help = "Importe des agents depuis un dossier au format .claude/agents/*.md (en-tête YAML + prompt système)."

    def add_arguments(self, parser):
        parser.add_argument("folder", nargs="?", default=None, help="Dossier (défaut : backend/config/agents)")
        parser.add_argument("--dry-run", action="store_true", help="Afficher sans rien enregistrer")
        parser.add_argument(
            "--if-empty", action="store_true",
            help="Ne rien faire si des agents existent déjà (n'écrase pas les modifications faites dans l'interface)",
        )

    def handle(self, folder=None, dry_run=False, if_empty=False, **_):
        if if_empty and Agent.objects.exists():
            self.stdout.write("Agents déjà présents : import ignoré.")
            return
        folder = Path(folder or Path(settings.BASE_DIR) / "config" / "agents")
        if not folder.is_dir():
            raise CommandError(f"Dossier introuvable : {folder}")
        created = updated = errors = 0
        for f in sorted(folder.glob("*.md")):
            try:
                data = parse_agent_file(f.read_text(encoding="utf-8"), f.name)
            except AgentFileError as e:
                errors += 1
                self.stderr.write(self.style.WARNING(f"Ignoré : {e}"))
                continue
            model = resolve_model(data["model"])
            notes = []
            if data["model"] and model is None:
                notes.append(f"modèle « {data['model']} » absent des paniers : le routeur choisira")
            if not data["kinds"]:
                notes.append("aucun type (kinds) : jamais choisi automatiquement")
            if not dry_run:
                _, was_created = Agent.objects.update_or_create(
                    slug=data["slug"],
                    defaults={
                        "description": data["description"],
                        "system_prompt": data["system_prompt"],
                        "kinds": data["kinds"],
                        "default_model": model,
                        "source": str(f),
                    },
                )
            else:
                was_created = not Agent.objects.filter(slug=data["slug"]).exists()
            created += was_created
            updated += not was_created
            suffix = f" ({'; '.join(notes)})" if notes else ""
            self.stdout.write(f"{'+' if was_created else '~'} {data['slug']} {data['kinds']}{suffix}")
        prefix = "[simulation] " if dry_run else ""
        self.stdout.write(self.style.SUCCESS(f"{prefix}{created} créé(s), {updated} mis à jour, {errors} ignoré(s)."))
