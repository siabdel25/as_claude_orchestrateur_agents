"""Routeur : choisit le panier puis le modèle de chaque sous-tâche.

Règles (routing.yaml, relu dès qu'il change) :
- `rules` donne le panier de départ par type de sous-tâche, `default` sinon ;
- `fallback` donne l'ordre de repli (local -> cloud -> claude) ;
- une sous-tâche `sensitive` ne passe JAMAIS par le panier cloud (OpenRouter).
"""
import os
import threading

import yaml
from django.conf import settings

from .models import AIModel, Basket

BASKETS = {b.value for b in Basket}
_lock = threading.Lock()
_cache = {"path": None, "mtime": None, "rules": None}


class RoutingError(Exception):
    pass


def validate_rules(data):
    if not isinstance(data, dict):
        raise RoutingError("routing.yaml doit contenir un dictionnaire")
    rules = data.get("rules") or {}
    default = data.get("default", "local")
    fallback = data.get("fallback") or ["local", "cloud", "claude"]
    if not isinstance(rules, dict):
        raise RoutingError("'rules' doit être un dictionnaire type -> panier")
    for kind, basket in rules.items():
        if basket not in BASKETS:
            raise RoutingError(f"Panier inconnu pour '{kind}' : {basket}")
    if default not in BASKETS:
        raise RoutingError(f"Panier par défaut inconnu : {default}")
    if not isinstance(fallback, list) or any(b not in BASKETS for b in fallback) or len(set(fallback)) != len(fallback):
        raise RoutingError("'fallback' doit être une liste de paniers distincts")
    return {"rules": {str(k): v for k, v in rules.items()}, "default": default, "fallback": fallback}


def load_rules():
    path = settings.ROUTING_FILE
    mtime = os.path.getmtime(path)
    with _lock:
        if _cache["path"] != path or _cache["mtime"] != mtime:
            with open(path, encoding="utf-8") as f:
                _cache["rules"] = validate_rules(yaml.safe_load(f))
            _cache.update(path=path, mtime=mtime)
        return _cache["rules"]


def is_allowed(model, subtask):
    """Règle bloquante : rien de sensible vers OpenRouter."""
    return not (subtask.sensitive and model.basket == Basket.CLOUD)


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


def first_model(basket, exclude=()):
    return (
        AIModel.objects.filter(basket=basket, active=True)
        .exclude(pk__in=[m.pk for m in exclude])
        .order_by("priority", "id")
        .first()
    )


def candidates(subtask):
    """Liste ordonnée des modèles à essayer : modèle forcé, puis le premier modèle actif de chaque panier de la chaîne."""
    result = []
    if subtask.model_id and subtask.model.active and is_allowed(subtask.model, subtask):
        result.append(subtask.model)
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
