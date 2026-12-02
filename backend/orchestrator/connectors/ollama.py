"""Adaptateur Ollama (panier local) via l'API native /api/chat.

L'API native permet de régler par appel la taille du contexte (`num_ctx`, défini par modèle dans
routing.yaml) et de couper la réflexion des modèles qui « pensent » (`think: false`), ce que
l'endpoint compatible OpenAI ne permet pas.
"""
import re

import httpx
from django.conf import settings

from .base import CallResult, ConnectorError

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


def base_url():
    url = settings.OLLAMA_URL.rstrip("/")
    return url[:-3] if url.endswith("/v1") else url


def call_ollama(model, system, prompt, *, num_ctx=None, images=None, json_schema=None):
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    user = {"role": "user", "content": prompt}
    if images:
        user["images"] = list(images)  # base64 : modèles de vision (pages de PDF, photos)
    messages.append(user)
    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
        "options": {"num_ctx": int(num_ctx or settings.OLLAMA_NUM_CTX)},
    }
    if settings.OLLAMA_THINK is not None:
        payload["think"] = settings.OLLAMA_THINK
    if json_schema:
        payload["format"] = json_schema  # sortie JSON contrainte par Ollama
    try:
        r = httpx.post(f"{base_url()}/api/chat", json=payload, timeout=settings.LLM_TIMEOUT)
    except httpx.HTTPError as e:
        raise ConnectorError(f"local:{model} injoignable : {e.__class__.__name__}") from e
    if r.status_code >= 400:
        try:
            detail = r.json().get("error", "")
        except ValueError:
            detail = r.text[:200]
        raise ConnectorError(f"local:{model} a renvoyé HTTP {r.status_code} : {detail}")
    try:
        data = r.json()
    except ValueError as e:
        raise ConnectorError(f"Réponse illisible de local:{model}") from e
    if data.get("done_reason") == "length":
        raise ConnectorError(
            f"Réponse de local:{model} tronquée (limite de contexte atteinte : num_ctx={payload['options']['num_ctx']})"
        )
    text = _THINK.sub("", (data.get("message") or {}).get("content") or "").strip()
    if not text:
        raise ConnectorError(f"Réponse vide de local:{model}")
    return CallResult(text, int(data.get("prompt_eval_count") or 0), int(data.get("eval_count") or 0), model)
