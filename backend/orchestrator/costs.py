from decimal import Decimal

from django.db.models import Sum

MILLION = Decimal(1_000_000)
MICRO = Decimal("0.000001")


def money(value):
    """Montant en $ formaté de façon stable pour l'API (6 décimales), quel que soit le moteur de base."""
    return str(Decimal(value or 0).quantize(MICRO))


def cost(model, tokens_in, tokens_out):
    """Coût en $ d'un appel. Les modèles locaux ont des coûts à 0."""
    if model is None:
        return Decimal(0)
    return (Decimal(tokens_in) * model.cost_in + Decimal(tokens_out) * model.cost_out) / MILLION


def mission_spent(mission_or_id):
    """Dépense réelle d'une mission : somme du journal des appels (plan, exécutions, relectures, reprises)."""
    from .models import CallLog

    mission_id = getattr(mission_or_id, "pk", mission_or_id)
    return CallLog.objects.filter(mission_id=mission_id).aggregate(s=Sum("cost_usd"))["s"] or Decimal(0)


def over_budget(mission):
    return mission_spent(mission) >= mission.budget_usd
