"""Routeur : choisit le panier puis le modèle (ou l'outil) de chaque sous-tâche.

Règles (routing.yaml, relu dès qu'il change ; les règles du domaine de la mission priment) :
- `rules` donne le panier de départ par type de sous-tâche, `default` sinon ;
- `fallback` donne l'ordre de repli (tool -> local -> cloud -> claude) ; un outil qui couvre le type passe en premier ;
- une sous-tâche `sensitive`, ou d'un domaine sans cloud, ne passe JAMAIS par le panier cloud (OpenRouter) ;
- le modèle forcé, puis le modèle préféré de l'agent, sont essayés en premier ;
- dans chaque panier, les modèles préférés du domaine (dans leur ordre) remplacent le choix global ;
- les types « média » (image, vidéo, audio…) ne vont qu'aux workflows ComfyUI (`comfy:…`), et inversement.
"""
from django.conf import settings

from . import routing_config, tools
from .models import AIModel, Basket
from .routing_config import ConfigError

RoutingError = ConfigError
COMFY_PREFIX = "comfy:"


def load_rules():
    return routing_config.read()


def is_comfy(model):
    return model.name.startswith(COMFY_PREFIX)


def is_tool(model):
    return model.basket == Basket.TOOL


def is_media_kind(kind):
    return kind in settings.MEDIA_KINDS


def domain_of(subtask):
    mission = subtask.mission
    domain = mission.domain if mission.domain_id else None
    return domain if domain is not None and domain.active else None


def confidential(subtask):
    """Sous-tâche sensible, ou mission d'un domaine qui interdit le cloud."""
    domain = domain_of(subtask)
    return subtask.sensitive or (domain is not None and not domain.cloud_allowed)


def is_allowed(model, subtask):
    """Règles bloquantes : rien de confidentiel vers OpenRouter ; outil seulement pour ses types ; média ↔ ComfyUI."""
    if model.basket == Basket.CLOUD and confidential(subtask):
        return False
    if is_tool(model):
        return tools.covers(model.name, subtask.kind)
    return is_comfy(model) == is_media_kind(subtask.kind)


def rule_basket(subtask):
    r = load_rules()
    domain = domain_of(subtask)
    if domain is not None and subtask.kind in (domain.rules or {}):
        return domain.rules[subtask.kind]
    return r["rules"].get(subtask.kind, r["default"])


def start_basket(subtask):
    basket = subtask.model.basket if subtask.model_id else rule_basket(subtask)
    if basket == Basket.CLOUD and confidential(subtask):
        basket = Basket.LOCAL
    return basket


def tool_available(subtask):
    return subtask.kind in tools.kinds() and AIModel.objects.filter(basket=Basket.TOOL, active=True).exists()


def basket_chain(subtask):
    order = load_rules()["fallback"]
    start = start_basket(subtask)
    chain = order[order.index(start):] if start in order else [start, *order]
    if not tool_available(subtask):
        chain = [b for b in chain if b != Basket.TOOL]
    elif Basket.TOOL not in chain:
        chain = [Basket.TOOL, *chain]  # « un outil passe en premier, avant même le panier local »
    if confidential(subtask):
        chain = [b for b in chain if b != Basket.CLOUD]
    return chain


def first_model(basket, exclude=(), comfy=False):
    qs = AIModel.objects.filter(basket=basket, active=True).exclude(pk__in=[m.pk for m in exclude])
    qs = qs.filter(name__startswith=COMFY_PREFIX) if comfy else qs.exclude(name__startswith=COMFY_PREFIX)
    return qs.order_by("priority", "id").first()


def domain_models(subtask, basket=None):
    """Modèles préférés du domaine de la mission (ordre de préférence), actifs et autorisés."""
    domain = domain_of(subtask)
    if domain is None:
        return []
    prefs = domain.preferred.select_related("model").filter(model__active=True)
    if basket is not None:
        prefs = prefs.filter(model__basket=basket)
    return [p.model for p in prefs if is_allowed(p.model, subtask)]


def basket_models(basket, subtask, exclude):
    """Modèles à essayer dans un panier : ceux du domaine s'il en définit, sinon le choix global."""
    preferred_by_domain = domain_models(subtask, basket)
    if preferred_by_domain:
        return [m for m in preferred_by_domain if m not in exclude]
    if basket == Basket.TOOL:
        qs = AIModel.objects.filter(basket=Basket.TOOL, active=True).order_by("priority", "id")
        return [m for m in qs if tools.covers(m.name, subtask.kind) and m not in exclude]
    m = first_model(basket, exclude=exclude)
    return [m] if m is not None else []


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
    """Liste ordonnée des modèles et outils à essayer.

    Ordre : modèle forcé à la main, puis outils qui couvrent le type (« avant même le panier local »),
    puis modèle préféré de l'agent, puis la chaîne de repli.
    """
    prefs = preferred(subtask)
    forced = [m for m in prefs if subtask.model_id and m.pk == subtask.model_id]
    result = list(forced)
    if not is_media_kind(subtask.kind) and Basket.TOOL in basket_chain(subtask):
        result += basket_models(Basket.TOOL, subtask, exclude=result)
    result += [m for m in prefs if m not in result]
    if is_media_kind(subtask.kind):
        # Média : workflows ComfyUI du domaine d'abord, puis tous les workflows actifs (panier local), par priorité.
        qs = AIModel.objects.filter(basket=Basket.LOCAL, active=True, name__startswith=COMFY_PREFIX)
        for m in domain_models(subtask, Basket.LOCAL) + list(qs.order_by("priority", "id")):
            if m not in result and is_allowed(m, subtask):
                result.append(m)
        return result
    for basket in basket_chain(subtask):
        has_domain_list = bool(domain_models(subtask, basket))
        if not has_domain_list and basket != Basket.TOOL and any(m.basket == basket for m in result):
            continue
        result += basket_models(basket, subtask, exclude=result)
    return [m for m in result if is_allowed(m, subtask)]


def lead_model():
    """Le modèle Claude qui planifie, relit et reprend les tâches."""
    m = first_model(Basket.CLAUDE)
    if m is None:
        raise RoutingError("Aucun modèle Claude actif : ajoutez-en un dans le panier claude")
    return m
