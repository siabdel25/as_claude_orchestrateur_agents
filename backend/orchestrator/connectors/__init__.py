"""Point d'entrée unique vers les exécutants : call(basket, model, system, prompt)."""
from .base import CallResult, ConnectorError
from .claude import call_claude
from .ollama import call_ollama
from .openai_compat import call_openai_compat

__all__ = ["CallResult", "ConnectorError", "call"]


def call(basket, model, system, prompt, *, json_schema=None, effort=None, num_ctx=None):
    if basket == "claude":
        return call_claude(model, system, prompt, json_schema=json_schema, effort=effort)
    if basket == "local":
        # ComfyUI (noms "comfy:…") arrive en semaine 4.
        return call_ollama(model, system, prompt, num_ctx=num_ctx)
    if basket == "cloud":
        return call_openai_compat(basket, model, system, prompt)
    raise ValueError(f"Panier inconnu : {basket}")
