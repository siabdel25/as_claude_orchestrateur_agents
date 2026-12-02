from decimal import Decimal

MILLION = Decimal(1_000_000)


def cost(model, tokens_in, tokens_out):
    """Coût en $ d'un appel. Les modèles locaux ont des coûts à 0."""
    if model is None:
        return Decimal(0)
    return (Decimal(tokens_in) * model.cost_in + Decimal(tokens_out) * model.cost_out) / MILLION


def mission_spent(mission):
    total = sum((st.cost_usd for st in mission.subtasks.all()), Decimal(0))
    return total + mission.claude_cost
