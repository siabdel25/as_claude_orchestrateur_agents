"""Client OpenAI-compatible commun à Ollama (local) et OpenRouter (cloud)."""
import re

import openai
from django.conf import settings

from .base import CallResult, ConnectorError

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
_clients = {}


def get_client(basket):
    if basket not in _clients:
        if basket == "local":
            _clients[basket] = openai.OpenAI(
                base_url=settings.OLLAMA_URL, api_key="ollama", timeout=settings.LLM_TIMEOUT, max_retries=1
            )
        elif basket == "cloud":
            if not settings.OPENROUTER_API_KEY:
                raise ConnectorError("OPENROUTER_API_KEY absente : panier cloud indisponible")
            _clients[basket] = openai.OpenAI(
                base_url=settings.OPENROUTER_URL,
                api_key=settings.OPENROUTER_API_KEY,
                timeout=settings.LLM_TIMEOUT,
                max_retries=1,
                default_headers={"X-Title": "harness"},
            )
        else:
            raise ValueError(f"Panier inconnu pour le client OpenAI-compatible : {basket}")
    return _clients[basket]


def call_openai_compat(basket, model, system, prompt):
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    try:
        r = get_client(basket).chat.completions.create(model=model, messages=messages)
    except openai.APIStatusError as e:
        raise ConnectorError(f"{basket}:{model} a renvoyé HTTP {e.status_code}") from e
    except (openai.APIConnectionError, openai.APITimeoutError) as e:
        raise ConnectorError(f"{basket}:{model} injoignable : {e.__class__.__name__}") from e

    if not r.choices:
        raise ConnectorError(f"{basket}:{model} n'a renvoyé aucun choix")
    text = _THINK.sub("", r.choices[0].message.content or "").strip()
    if not text:
        raise ConnectorError(f"Réponse vide de {basket}:{model}")
    usage = r.usage
    return CallResult(
        text,
        usage.prompt_tokens if usage else 0,
        usage.completion_tokens if usage else 0,
        getattr(r, "model", None) or model,
    )
