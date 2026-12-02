"""Point d'entrée unique vers les exécutants : call(basket, model, system, prompt)."""
from . import gpu
from .base import CallResult, ConnectorError
from .claude import call_claude
from .comfy import call_comfy
from .ollama import call_ollama
from .openai_compat import call_openai_compat

__all__ = ["CallResult", "ConnectorError", "call"]


def call(basket, model, system, prompt, *, json_schema=None, effort=None, num_ctx=None, workdir=None, files=None,
         images=None):
    if basket == "tool":
        from ..tools import call_tool

        return call_tool(model, files=files, workdir=workdir)
    if basket == "claude":
        return call_claude(model, system, prompt, json_schema=json_schema, effort=effort)
    if basket == "local":
        if model.startswith("comfy:"):
            gpu.use("comfy")
            return call_comfy(model, prompt, workdir=workdir)
        gpu.use("ollama")
        return call_ollama(model, system, prompt, num_ctx=num_ctx, images=images, json_schema=json_schema)
    if basket == "cloud":
        return call_openai_compat(basket, model, system, prompt)
    raise ValueError(f"Panier inconnu : {basket}")
