"""Bibliothèque d'agents : lecture / écriture au format `.claude/agents/*.md`, choix d'un agent pour une sous-tâche."""
import re
from pathlib import Path

import yaml
from django.utils.text import slugify

from .models import Agent, AIModel

_FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", re.DOTALL)
# Alias de modèles utilisés par Claude Code dans .claude/agents : sans correspondance directe, le routeur décide.
_CLAUDE_CODE_ALIASES = {"inherit", "sonnet", "opus", "haiku", "fable"}


class AgentFileError(ValueError):
    pass


def parse_agent_file(text, filename="?"):
    """Renvoie un dict {slug, description, system_prompt, kinds, model}. Lève AgentFileError si le fichier est invalide."""
    m = _FRONT.match(text.lstrip("﻿"))
    if not m:
        raise AgentFileError(f"{filename} : en-tête YAML (--- … ---) absent")
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as e:
        raise AgentFileError(f"{filename} : en-tête YAML invalide ({e.__class__.__name__})") from e
    if not isinstance(meta, dict):
        raise AgentFileError(f"{filename} : l'en-tête doit être un dictionnaire")
    slug = slugify(str(meta.get("name") or Path(filename).stem))[:80]
    if not slug:
        raise AgentFileError(f"{filename} : nom d'agent manquant")
    body = m.group(2).strip()
    if not body:
        raise AgentFileError(f"{filename} : prompt système vide")
    kinds = meta.get("kinds") or []
    if isinstance(kinds, str):
        kinds = [k.strip() for k in kinds.split(",")]
    if not isinstance(kinds, list):
        raise AgentFileError(f"{filename} : 'kinds' doit être une liste")
    return {
        "slug": slug,
        "description": str(meta.get("description") or "")[:255],
        "system_prompt": body,
        "kinds": sorted({str(k).strip().lower() for k in kinds if str(k).strip()}),
        "model": str(meta.get("model") or "").strip(),
    }


def resolve_model(name):
    if not name or name in _CLAUDE_CODE_ALIASES:
        return None
    return AIModel.objects.filter(name=name).first()


def format_agent_file(agent):
    meta = {"name": agent.slug, "description": agent.description}
    if agent.default_model_id:
        meta["model"] = agent.default_model.name
    meta["kinds"] = list(agent.kinds)
    head = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, default_flow_style=None).strip()
    return f"---\n{head}\n---\n\n{agent.system_prompt.strip()}\n"


def pool(domain=None):
    """Agents utilisables : ceux du domaine s'il en a (« Claude ne planifie qu'avec les agents du domaine »), sinon tous."""
    qs = Agent.objects.filter(active=True).select_related("default_model")
    if domain is not None and domain.agents.exists():
        qs = qs.filter(domains=domain)
    return qs


def for_kind(kind, domain=None):
    """Premier agent actif (ordre alphabétique) qui couvre ce type de sous-tâche, parmi ceux du domaine."""
    for agent in pool(domain):
        if kind in (agent.kinds or []):
            return agent
    return None


def catalog(domain=None):
    """Liste courte des agents pour le prompt du planificateur."""
    lines = []
    for a in pool(domain):
        if a.kinds:
            lines.append(f"- {a.slug} (types : {', '.join(a.kinds)}) : {a.description}")
    return "\n".join(lines)


def agent_kinds(domain=None):
    kinds = set()
    for a in pool(domain):
        kinds.update(a.kinds or [])
    return kinds
