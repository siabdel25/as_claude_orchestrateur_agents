"""Point d'entrée unique vers les exécutants : call(basket, model, system, prompt)."""
from .base import CallResult, ConnectorError
from .claude import call_claude
from .openai_compat import call_openai_compat

__all__ = ["CallResult", "ConnectorError", "call"]


def call(basket, model, system, prompt, *, json_schema=None, effort=None):
    if basket == "claude":
        return call_claude(model, system, prompt, json_schema=json_schema, effort=effort)
    if basket in ("local", "cloud"):
        # ComfyUI (noms "comfy:…") arrive en semaine 4.
        return call_openai_compat(basket, model, system, prompt)
    raise ValueError(f"Panier inconnu : {basket}")
