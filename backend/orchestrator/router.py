"""Routeur : choisit le panier puis le modèle de chaque sous-tâche.

Règles (routing.yaml, relu dès qu'il change) :
- `rules` donne le panier de départ par type de sous-tâche, `default` sinon ;
- `fallback` donne l'ordre de repli (local -> cloud -> claude) ;
- une sous-tâche `sensitive` ne passe JAMAIS par le panier cloud (OpenRouter) ;
- le modèle forcé, puis le modèle préféré de l'agent, sont essayés en premier ;
- les types « média » (image, vidéo, audio…) ne vont qu'aux workflows ComfyUI (`comfy:…`), et inversement.
"""
from django.conf import settings

from . import routing_config
from .models import AIModel, Basket
from .routing_config import ConfigError

RoutingError = ConfigError


def load_rules():
    return routing_config.read()


COMFY_PREFIX = "comfy:"


def is_comfy(model):
    return model.name.startswith(COMFY_PREFIX)


def is_media_kind(kind):
    return kind in settings.MEDIA_KINDS


def is_allowed(model, subtask):
    """Règle bloquante : rien de sensible vers OpenRouter. Média ↔ ComfyUI uniquement."""
    if subtask.sensitive and model.basket == Basket.CLOUD:
        return False
    return is_comfy(model) == is_media_kind(subtask.kind)


def start_basket(subtask):
    if subtask.model_id:
        return subtask.model.basket
    r = load_rules()
    basket = r["rules"].get(subtask.kind, r["default"])
    if subtask.sensitive and basket == Basket.CLOUD:
        basket = Basket.LOCAL
    return basket


def basket_chain(subtask):
    order = load_rules()["fallback"]
    start = start_basket(subtask)
    chain = order[order.index(start):] if start in order else [start, *order]
    if subtask.sensitive:
        chain = [b for b in chain if b != Basket.CLOUD]
    return chain


def first_model(basket, exclude=(), comfy=False):
    qs = AIModel.objects.filter(basket=basket, active=True).exclude(pk__in=[m.pk for m in exclude])
    qs = qs.filter(name__startswith=COMFY_PREFIX) if comfy else qs.exclude(name__startswith=COMFY_PREFIX)
    return qs.order_by("priority", "id").first()


def preferred(subtask):
    """Modèle forcé à la main, puis modèle par défaut de l'agent."""
    out = []
    if subtask.model_id:
        out.append(subtask.model)
    agent = subtask.agent if subtask.agent_id else None
    if agent is not None and agent.default_model_id and agent.default_model not in out:
        out.append(agent.default_model)
    return [m for m in out if m.active and is_allowed(m, subtask)]


def candidates(subtask):
    """Liste ordonnée des modèles à essayer."""
    result = preferred(subtask)
    if is_media_kind(subtask.kind):
        # Média : uniquement les workflows ComfyUI actifs (panier local), par priorité.
        qs = AIModel.objects.filter(basket=Basket.LOCAL, active=True, name__startswith=COMFY_PREFIX)
        result += [m for m in qs.order_by("priority", "id") if m not in result]
        return result
    for basket in basket_chain(subtask):
        if any(m.basket == basket for m in result):
            continue
        m = first_model(basket, exclude=result)
        if m is not None:
            result.append(m)
    return [m for m in result if is_allowed(m, subtask)]


def lead_model():
    """Le modèle Claude qui planifie, relit et reprend les tâches."""
    m = first_model(Basket.CLAUDE)
    if m is None:
        raise RoutingError("Aucun modèle Claude actif : ajoutez-en un dans le panier claude")
    return m
