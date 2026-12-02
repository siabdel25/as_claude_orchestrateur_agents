"""Adaptateur Claude (API Messages, SDK officiel anthropic).

Isolé ici pour pouvoir passer plus tard au Claude Agent SDK sans toucher au reste.
"""
import anthropic
from django.conf import settings

from .base import CallResult, ConnectorError

FALLBACK_BETA = "server-side-fallback-2026-07-01"

_client = None


def get_client():
    global _client
    if _client is None:
        # Lit ANTHROPIC_API_KEY (ou un profil `ant auth login`) dans l'environnement.
        _client = anthropic.Anthropic(timeout=settings.LLM_TIMEOUT, max_retries=2)
    return _client


def call_claude(model, system, prompt, *, json_schema=None, effort=None, max_tokens=None):
    kwargs = {
        "model": model,
        "max_tokens": max_tokens or settings.CLAUDE_MAX_TOKENS,
        "messages": [{"role": "user", "content": prompt}],
    }
    if system:
        kwargs["system"] = system
    output_config = {}
    if effort:
        output_config["effort"] = effort
    if json_schema:
        output_config["format"] = {"type": "json_schema", "schema": json_schema}
    if output_config:
        kwargs["output_config"] = output_config
    if settings.CLAUDE_FALLBACKS:
        kwargs["betas"] = [FALLBACK_BETA]
        kwargs["fallbacks"] = settings.CLAUDE_FALLBACKS

    try:
        r = get_client().beta.messages.create(**kwargs)
    except anthropic.APIStatusError as e:
        raise ConnectorError(f"Claude a renvoyé HTTP {e.status_code} : {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise ConnectorError(f"Claude injoignable : {e}") from e
    except anthropic.AnthropicError as e:
        raise ConnectorError(f"Erreur du SDK Claude : {e.__class__.__name__}") from e
    except TypeError as e:
        # Le SDK lève TypeError quand aucune authentification n'est configurée.
        if "authentication" not in str(e).lower():
            raise
        raise ConnectorError("Aucune clé Anthropic configurée (ANTHROPIC_API_KEY)") from e

    if r.stop_reason == "refusal":
        category = getattr(r.stop_details, "category", None) if r.stop_details else None
        raise ConnectorError(f"Claude a refusé la requête (catégorie : {category})")
    if r.stop_reason == "max_tokens":
        raise ConnectorError("Réponse de Claude tronquée (max_tokens atteint)")
    text = "".join(b.text for b in r.content if b.type == "text").strip()
    if not text:
        raise ConnectorError("Réponse vide de Claude")
    return CallResult(text, r.usage.input_tokens, r.usage.output_tokens, r.model)
