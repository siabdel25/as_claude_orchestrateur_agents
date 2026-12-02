from pathlib import Path

from django.core.management.base import BaseCommand

from orchestrator.agents import format_agent_file
from orchestrator.models import Agent


class Command(BaseCommand):
    help = "Exporte les agents au format .claude/agents/*.md (un fichier par agent)."

    def add_arguments(self, parser):
        parser.add_argument("folder")

    def handle(self, folder, **_):
        out = Path(folder)
        out.mkdir(parents=True, exist_ok=True)
        n = 0
        for agent in Agent.objects.select_related("default_model"):
            (out / f"{agent.slug}.md").write_text(format_agent_file(agent), encoding="utf-8")
            n += 1
        self.stdout.write(self.style.SUCCESS(f"{n} agent(s) écrit(s) dans {out}."))
