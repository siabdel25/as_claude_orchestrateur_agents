"""Exécution séquentielle d'une mission en ligne de commande (sans Celery).

    python manage.py run_mission "Écris une fonction slugify et ses tests"
    python manage.py run_mission --id 3 --yes
"""
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError

from orchestrator import services
from orchestrator.costs import mission_spent
from orchestrator.models import Mission, MissionStatus


class Command(BaseCommand):
    help = "Planifie une mission avec Claude, affiche le plan, puis l'exécute sous-tâche par sous-tâche."

    def add_arguments(self, parser):
        parser.add_argument("prompt", nargs="?", help="Texte de la mission")
        parser.add_argument("--id", type=int, help="Reprendre une mission existante en statut 'planned'")
        parser.add_argument("--budget", type=Decimal, default=Decimal("1"))
        parser.add_argument("--yes", action="store_true", help="Valider le plan sans confirmation")
        parser.add_argument("--plan-only", action="store_true", help="S'arrêter après le plan")

    def handle(self, prompt=None, id=None, budget=None, yes=False, plan_only=False, **_):
        if id:
            try:
                mission = Mission.objects.get(pk=id)
            except Mission.DoesNotExist as e:
                raise CommandError(f"Mission {id} introuvable") from e
        elif prompt:
            mission = Mission.objects.create(prompt=prompt, budget_usd=budget)
            self.stdout.write(f"Mission {mission.pk} créée, planification par Claude…")
            services.plan_mission(mission)
            mission.refresh_from_db()
        else:
            raise CommandError("Donnez le texte de la mission ou --id")

        if mission.status != MissionStatus.PLANNED:
            raise CommandError(f"Mission {mission.pk} en statut '{mission.status}'. {mission.error}")

        self.stdout.write(self.style.MIGRATE_HEADING(f"\nPlan de la mission {mission.pk}"))
        for st in mission.subtasks.all():
            flag = " [sensible]" if st.sensitive else ""
            deps = f" (après {', '.join(st.depends_on)})" if st.depends_on else ""
            agent = f" · agent {st.agent.slug}" if st.agent_id else ""
            self.stdout.write(f"  {st.ref} · {st.kind}{agent}{flag}{deps}\n    {st.instruction}")
        if plan_only:
            return
        if not yes and input("\nValider et exécuter ? [o/N] ").strip().lower() not in ("o", "oui", "y", "yes"):
            self.stdout.write("Plan conservé, mission non lancée.")
            return

        def on_step(st, step):
            model = st.model.name if st.model else "-"
            self.stdout.write(f"  [{st.ref}] {step:<13} {st.status:<10} {model}")

        services.run_mission_sequential(mission, on_step=on_step)
        mission.refresh_from_db()

        self.stdout.write(self.style.MIGRATE_HEADING("\nRésultats"))
        for st in mission.subtasks.all():
            self.stdout.write(self.style.HTTP_INFO(f"\n## {st.ref} · {st.kind} · {st.status}"))
            self.stdout.write(st.result or st.error)
        if mission.result:
            self.stdout.write(self.style.MIGRATE_HEADING("\nLivrable final"))
            self.stdout.write(mission.result)
        if mission.error:
            self.stdout.write(self.style.WARNING(mission.error))
        self.stdout.write(
            f"\nMission {mission.pk} : {mission.status} · dépense {mission_spent(mission):.4f} $ "
            f"(dont Claude plan/relecture {mission.claude_cost:.4f} $)"
        )
