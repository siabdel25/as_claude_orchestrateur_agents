"""Appels journalisés : chaque appel à un modèle crée une ligne CallLog (succès ou échec)."""
import os
import time

from django.conf import settings
from django.db.models import F

from . import connectors
from .costs import cost
from .models import Basket, CallLog, CallRole, Mission

MASK = "[secret masqué]"
_SECRET_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENROUTER_API_KEY", "DJANGO_SECRET_KEY", "POSTGRES_PASSWORD")


def _secrets():
    values = {os.environ.get(name, "") for name in _SECRET_ENV}
    values |= {getattr(settings, "OPENROUTER_API_KEY", ""), getattr(settings, "SECRET_KEY", "")}
    return sorted((v for v in values if v and len(v) >= 8), key=len, reverse=True)


def redact(text):
    """Les clés ne doivent jamais apparaître dans le journal, même si un prompt ou une erreur les contenait."""
    if not text:
        return text
    for secret in _secrets():
        text = text.replace(secret, MASK)
    return text


def logged_call(*, mission_id, role, model, system, prompt, subtask_id=None, json_schema=None, effort=None,
                reviewed_model_name="", workdir=None, files=None, images=None):
    """Appelle le modèle, journalise, et impute le coût Claude d'orchestration (plan, relecture) à la mission.

    Renvoie (CallResult, coût, CallLog). Relance ConnectorError après l'avoir journalisée.
    """
    started = time.monotonic()
    entry = CallLog(
        mission_id=mission_id,
        subtask_id=subtask_id,
        role=role,
        model=model,
        model_name=model.name,
        basket=model.basket,
        system=redact(system or ""),
        prompt=redact(prompt) + (f"\n\n[{len(images)} image(s) jointe(s)]" if images else "")
        + (f"\n\n[fichiers : {', '.join(f.name for f in files)}]" if files and model.basket == Basket.TOOL else ""),
        reviewed_model_name=reviewed_model_name,
    )
    try:
        res = connectors.call(
            model.basket, model.name, system, prompt,
            json_schema=json_schema, effort=effort, num_ctx=model.context_length,
            workdir=workdir, files=files, images=images,
        )
    except connectors.ConnectorError as e:
        entry.ok = False
        entry.error = redact(str(e))
        entry.duration_ms = int((time.monotonic() - started) * 1000)
        entry.save()
        raise
    c = cost(model, res.tokens_in, res.tokens_out)
    entry.response = redact(res.text)
    entry.tokens_in, entry.tokens_out, entry.cost_usd = res.tokens_in, res.tokens_out, c
    entry.duration_ms = int((time.monotonic() - started) * 1000)
    entry.save()
    if model.basket == Basket.CLAUDE and role in (CallRole.PLAN, CallRole.REVIEW, CallRole.ASSEMBLE):
        Mission.objects.filter(pk=mission_id).update(claude_cost=F("claude_cost") + c)
    return res, c, entry
