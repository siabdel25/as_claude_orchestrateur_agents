"""Adaptateur ComfyUI (image, vidéo, musique) : workflow au format API + récupération des fichiers produits.

Un modèle `comfy:<nom>` correspond au workflow `config/workflows/<nom>.json`, exporté depuis ComfyUI
(« Export (API) »). Dans ce fichier, la consigne est insérée à la place de `{{prompt}}` (et `{{seed}}` est
remplacé par une graine aléatoire), où que se trouvent ces marqueurs.
"""
import json
import random
import time
import uuid
from pathlib import Path

import httpx
from django.conf import settings

from .. import artifacts
from .base import CallResult, ConnectorError

OUTPUT_KEYS = ("images", "gifs", "videos", "audio")


def workflow_path(model_name):
    name = model_name.split(":", 1)[1] if ":" in model_name else model_name
    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise ConnectorError(f"Nom de workflow invalide : {model_name}")
    return Path(settings.WORKFLOWS_DIR) / f"{name}.json"


def fill(node, prompt, seed):
    """Remplace {{prompt}} et {{seed}} dans toutes les valeurs du workflow."""
    if isinstance(node, dict):
        return {k: fill(v, prompt, seed) for k, v in node.items()}
    if isinstance(node, list):
        return [fill(v, prompt, seed) for v in node]
    if node == "{{seed}}":
        return seed
    if isinstance(node, str) and "{{prompt}}" in node:
        return node.replace("{{prompt}}", prompt)
    return node


def execution_error(status):
    """Résumé lisible de l'erreur d'exécution ComfyUI : nœud fautif, type et message de l'exception."""
    for kind, data in status.get("messages") or []:
        if kind == "execution_error" and isinstance(data, dict):
            node = f"{data.get('node_type', '?')} (nœud {data.get('node_id', '?')})"
            return f"{node} : {data.get('exception_type', 'Erreur')}: {str(data.get('exception_message', '')).strip()[:500]}"
    return "erreur inconnue"


def call_comfy(model_name, prompt, *, workdir=None, poll=2.0):
    if not settings.COMFY_URL:
        raise ConnectorError("ComfyUI désactivé (COMFY_URL vide) : lancez le profil docker compose « comfy »")
    if workdir is None:
        raise ConnectorError("Dossier de travail de la mission manquant pour un job ComfyUI")
    path = workflow_path(model_name)
    if not path.is_file():
        raise ConnectorError(f"Workflow introuvable : {path.name} (exportez-le depuis ComfyUI au format API)")
    try:
        workflow = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ConnectorError(f"Workflow illisible : {path.name}") from e
    if "{{prompt}}" not in path.read_text(encoding="utf-8"):
        raise ConnectorError(f"Le workflow {path.name} ne contient pas le marqueur {{{{prompt}}}}")

    base = settings.COMFY_URL.rstrip("/")
    wf = fill(workflow, prompt, random.randint(1, 2**31 - 1))
    try:
        r = httpx.post(f"{base}/prompt", json={"prompt": wf, "client_id": uuid.uuid4().hex}, timeout=30)
        if r.status_code >= 400:
            raise ConnectorError(f"ComfyUI a refusé le workflow (HTTP {r.status_code}) : {r.text[:300]}")
        prompt_id = r.json()["prompt_id"]
        deadline = time.monotonic() + settings.COMFY_TIMEOUT
        while True:
            h = httpx.get(f"{base}/history/{prompt_id}", timeout=30).json()
            if prompt_id in h:
                entry = h[prompt_id]
                break
            if time.monotonic() > deadline:
                raise ConnectorError(f"ComfyUI : délai dépassé ({settings.COMFY_TIMEOUT} s)")
            time.sleep(poll)
        status = entry.get("status") or {}
        if status.get("status_str") == "error":
            raise ConnectorError(f"ComfyUI : échec du workflow {path.name} — {execution_error(status)}")
        files = []
        workdir.mkdir(parents=True, exist_ok=True)
        for node in (entry.get("outputs") or {}).values():
            for key in OUTPUT_KEYS:
                for item in node.get(key) or []:
                    if item.get("type") == "temp":
                        continue  # aperçus intermédiaires
                    data = httpx.get(f"{base}/view", params=item, timeout=120)
                    data.raise_for_status()
                    target = artifacts.unique_name(workdir, item["filename"])
                    target.write_bytes(data.content)
                    files.append(target)
    except httpx.HTTPError as e:
        raise ConnectorError(f"ComfyUI injoignable : {e.__class__.__name__}") from e
    except (KeyError, ValueError) as e:
        raise ConnectorError(f"Réponse inattendue de ComfyUI ({e.__class__.__name__})") from e
    if not files:
        raise ConnectorError(f"ComfyUI n'a produit aucun fichier (workflow {path.name})")
    mission_root = workdir.parent
    listing = "\n".join(f"- {f.relative_to(mission_root)}" for f in files)
    return CallResult(f"Fichiers produits :\n{listing}", 0, 0, model_name)
