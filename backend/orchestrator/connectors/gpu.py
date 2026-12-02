"""Une seule charge sur la carte : Ollama et ComfyUI ne se partagent jamais les 12 Go.

Les tâches GPU passent toutes par la file Celery `gpu` (un seul processus, concurrence 1) : on mémorise
le dernier utilisateur de la carte dans ce processus et on libère l'autre avant de changer.
"""
import logging

import httpx
from django.conf import settings

from .ollama import base_url as ollama_base_url

log = logging.getLogger("orchestrator")
_state = {"last": None}


def unload_ollama():
    """Décharge tous les modèles Ollama chargés (keep_alive: 0)."""
    try:
        models = httpx.get(f"{ollama_base_url()}/api/ps", timeout=5).json().get("models") or []
        for m in models:
            httpx.post(f"{ollama_base_url()}/api/generate", json={"model": m["name"], "keep_alive": 0}, timeout=30)
        return [m["name"] for m in models]
    except (httpx.HTTPError, ValueError, KeyError):
        log.warning("Impossible de décharger les modèles Ollama avant un job ComfyUI", exc_info=True)
        return []


def free_comfy():
    """Demande à ComfyUI de libérer la VRAM (modèles déchargés)."""
    if not settings.COMFY_URL:
        return False
    try:
        httpx.post(f"{settings.COMFY_URL.rstrip('/')}/free", json={"unload_models": True, "free_memory": True}, timeout=10)
        return True
    except httpx.HTTPError:
        log.warning("Impossible de libérer la VRAM de ComfyUI avant un appel Ollama", exc_info=True)
        return False


def use(target):
    """target : "ollama" ou "comfy". Libère l'autre occupant de la carte si besoin."""
    if _state["last"] == target:
        return
    if target == "comfy":
        unload_ollama()
    elif target == "ollama":
        free_comfy()
    _state["last"] = target


def reset():
    _state["last"] = None
