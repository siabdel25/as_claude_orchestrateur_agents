"""Rejoue les missions de référence d'un domaine et compare au résultat attendu (score, coût, durée, corrections).

    python manage.py run_benchmark documents
    python manage.py run_benchmark documents --case factures --no-review      # modèles seuls, sans Claude
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from orchestrator import benchmark


def pct(score):
    return "—" if score is None else f"{score * 100:.0f} %"


class Command(BaseCommand):
    help = "Exécute et note les missions de référence d'un domaine ; affiche l'écart avec l'exécution précédente."

    def add_arguments(self, parser):
        parser.add_argument("domain")
        parser.add_argument("--case", help="Un seul cas (nom)")
        parser.add_argument("--no-review", action="store_true",
                            help="Sans relecture ni assemblage par Claude : mesure les modèles et outils seuls")
        parser.add_argument("--planner", action="store_true", help="Faire planifier par Claude au lieu du plan fixe")
        parser.add_argument("--user", help="Propriétaire des missions (défaut : premier administrateur)")

    def handle(self, domain, case=None, no_review=False, planner=False, user=None, **_):
        owner = None
        if user:
            owner = get_user_model().objects.filter(username=user).first()
            if owner is None:
                raise CommandError(f"Utilisateur inconnu : {user}")
        try:
            cases = benchmark.load_cases(domain, case)
        except ValueError as e:
            raise CommandError(str(e)) from e
        for c in cases:
            self.stdout.write(self.style.MIGRATE_HEADING(f"\n{domain}/{c.name} — {c.data.get('description', '')}"))
            run = benchmark.run_case(c, owner=owner, review=not no_review, use_planner=planner)
            prev = benchmark.previous(run)
            delta = ""
            if prev is not None and prev.score is not None and run.score is not None:
                d = (run.score - prev.score) * 100
                delta = f" ({'+' if d >= 0 else ''}{d:.0f} pts vs {timezone.localtime(prev.created_at):%d/%m %H:%M})"
            self.stdout.write(
                f"  score {pct(run.score)}{delta} · coût {run.cost_usd:.4f} $ · {run.duration_s:.0f} s · "
                f"{run.corrections} correction(s) · mission {run.mission_id}"
            )
            self.stdout.write(f"  modèles : {', '.join(f'{k}={v}' for k, v in run.config.items())}")
            if run.error:
                self.stdout.write(self.style.WARNING(f"  {run.error[:300]}"))
            for e in (run.details.get("errors") or [])[:8]:
                self.stdout.write(f"  ✗ {e['record']} · {e['field']} : attendu {e['expected']!r}, obtenu {e['got']!r}")
            if run.details.get("error"):
                self.stdout.write(self.style.WARNING(f"  {run.details['error']}"))
