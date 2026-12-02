"""Lecture / écriture de config/routing.yaml, source de vérité du routeur.

- Lecture avec cache invalidé par la date de modification du fichier.
- Si le fichier contient `baskets`, la table AIModel est synchronisée à chaque changement du fichier
  (création / mise à jour ; un modèle absent du fichier est désactivé, jamais supprimé, pour garder l'historique).
- Les modifications faites dans l'interface passent par `save()` (règles) ou `export_models()` (paniers),
  qui réécrivent le fichier de façon atomique.
"""
import logging
import os
import tempfile
import threading
from decimal import Decimal, InvalidOperation

import yaml
from django.conf import settings
from django.db import IntegrityError, transaction

from .models import AIModel, Basket

log = logging.getLogger("orchestrator")

BASKETS = [b.value for b in Basket]
HEADER = (
    "# Configuration du routeur — source de vérité, relue à chaud.\n"
    "# Modifiable à la main ou depuis l'interface (Réglages / Paniers) : l'interface réécrit ce fichier.\n"
    "# Paniers : claude, cloud (OpenRouter), local (Ollama / ComfyUI). Coûts en $ par million de jetons.\n"
    "# Les sous-tâches \"sensitive\" ne passent jamais par le panier cloud.\n\n"
)

_lock = threading.RLock()
_cache = {"path": None, "mtime": None, "config": None}


class ConfigError(ValueError):
    pass


# --- Validation ---------------------------------------------------------

def _number(value, what):
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError) as e:
        raise ConfigError(f"{what} : nombre attendu") from e
    if d < 0:
        raise ConfigError(f"{what} : doit être positif")
    return d


def validate(data):
    if not isinstance(data, dict):
        raise ConfigError("Le fichier de routage doit contenir un dictionnaire")
    rules = data.get("rules") or {}
    default = data.get("default", "local")
    fallback = data.get("fallback") or ["tool", "local", "cloud", "claude"]
    if not isinstance(rules, dict):
        raise ConfigError("'rules' doit être un dictionnaire type -> panier")
    clean_rules = {}
    for kind, basket in rules.items():
        if basket not in BASKETS:
            raise ConfigError(f"Panier inconnu pour '{kind}' : {basket}")
        clean_rules[str(kind).strip()] = basket
    if default not in BASKETS:
        raise ConfigError(f"Panier par défaut inconnu : {default}")
    if not isinstance(fallback, list) or any(b not in BASKETS for b in fallback) or len(set(fallback)) != len(fallback):
        raise ConfigError("'fallback' doit être une liste de paniers distincts")

    budget = data.get("budget") or {}
    if not isinstance(budget, dict):
        raise ConfigError("'budget' doit être un dictionnaire")
    default_budget = _number(budget.get("default_mission_usd", 1), "budget.default_mission_usd")
    if default_budget == 0:
        raise ConfigError("budget.default_mission_usd doit être supérieur à 0")

    baskets = data.get("baskets")
    clean_baskets = None
    if baskets is not None:
        if not isinstance(baskets, dict) or any(b not in BASKETS for b in baskets):
            raise ConfigError("'baskets' doit avoir pour clés : " + ", ".join(BASKETS))
        clean_baskets, seen = {}, set()
        for basket, items in baskets.items():
            clean_baskets[basket] = []
            for item in items or []:
                if not isinstance(item, dict) or not str(item.get("name") or "").strip():
                    raise ConfigError(f"Panier {basket} : chaque modèle doit avoir un nom")
                name = str(item["name"]).strip()
                if name in seen:
                    raise ConfigError(f"Modèle présent deux fois : {name}")
                seen.add(name)
                priority = item.get("priority", 100)
                if not isinstance(priority, int) or priority < 0:
                    raise ConfigError(f"{name} : priorité entière positive attendue")
                num_ctx = item.get("num_ctx")
                if num_ctx is not None and (not isinstance(num_ctx, int) or not 512 <= num_ctx <= 1_048_576):
                    raise ConfigError(f"{name} : num_ctx doit être un entier entre 512 et 1048576")
                clean_baskets[basket].append(
                    {
                        "name": name,
                        "cost_in": _number(item.get("cost_in", 0), f"{name}.cost_in"),
                        "cost_out": _number(item.get("cost_out", 0), f"{name}.cost_out"),
                        "priority": priority,
                        "num_ctx": num_ctx,
                        "vision": bool(item.get("vision", False)),
                        "active": bool(item.get("active", True)),
                    }
                )
    return {
        "rules": clean_rules,
        "default": default,
        "fallback": fallback,
        "budget": {"default_mission_usd": default_budget},
        "baskets": clean_baskets,
    }


# --- Lecture ------------------------------------------------------------

def path():
    return settings.ROUTING_FILE


def read(sync=True):
    """Configuration courante. Si le fichier a changé et `sync`, la base est alignée sur ses paniers.

    `sync=False` sert à l'export depuis l'interface : la base vient d'être modifiée et fait foi ;
    la resynchroniser depuis l'ancien fichier écraserait cette modification.
    """
    p = path()
    mtime = os.path.getmtime(p)
    with _lock:
        if _cache["path"] != p or _cache["mtime"] != mtime:
            with open(p, encoding="utf-8") as f:
                config = validate(yaml.safe_load(f))
            _cache.update(path=p, mtime=mtime, config=config)
            if sync and config["baskets"] is not None:
                sync_models(config["baskets"])
        return _cache["config"]


def sync_models(baskets):
    """Aligne la table AIModel sur le fichier. Idempotent ; sûr si plusieurs processus le lancent."""
    names = set()
    with transaction.atomic():
        for basket, items in baskets.items():
            for item in items:
                names.add(item["name"])
                defaults = {k: item[k] for k in ("cost_in", "cost_out", "priority", "active")}
                defaults |= {"basket": basket, "context_length": item["num_ctx"], "vision": item["vision"]}
                try:
                    with transaction.atomic():
                        AIModel.objects.update_or_create(name=item["name"], defaults=defaults)
                except IntegrityError:  # créé en parallèle par un autre processus
                    AIModel.objects.filter(name=item["name"]).update(**defaults)
        AIModel.objects.exclude(name__in=names).filter(active=True).update(active=False)
    log.info("Paniers synchronisés depuis %s (%d modèles)", path(), len(names))


# --- Écriture -----------------------------------------------------------

def _flow(value):
    return yaml.safe_dump(value, allow_unicode=True, default_flow_style=True, sort_keys=False, width=1000).strip()


def _scalar(value):
    """Scalaire YAML (avec guillemets si nécessaire), sans le marqueur de fin de document."""
    return _flow([value])[1:-1]


def _to_yaml(config):
    """Sortie lisible et stable : une règle par ligne, un modèle par ligne (style du fichier d'origine)."""
    lines = [HEADER.rstrip("\n"), "", "# Type de sous-tâche -> panier de départ", "rules:"]
    rules = [f"  {_scalar(k)}: {v}" for k, v in sorted(config["rules"].items())]
    lines = lines[:-1] + ["rules: {}"] if not rules else lines + rules
    lines += [
        f"default: {config['default']}",
        "# Ordre de repli en cas d'échec",
        f"fallback: {_flow(list(config['fallback']))}",
        "",
        "budget:",
        f"  default_mission_usd: {float(config['budget']['default_mission_usd'])}",
    ]
    if config.get("baskets") is not None:
        lines += ["", "# Modèles de chaque panier. Priorité : plus petit = essayé en premier. num_ctx : contexte (local).",
                  "baskets:"]
        for b in BASKETS:
            items = config["baskets"].get(b, [])
            if not items:
                lines.append(f"  {b}: []")
                continue
            lines.append(f"  {b}:")
            for m in items:
                entry = {
                    "name": m["name"],
                    "cost_in": float(m["cost_in"]),
                    "cost_out": float(m["cost_out"]),
                    "priority": int(m["priority"]),
                    **({"num_ctx": int(m["num_ctx"])} if m.get("num_ctx") else {}),
                    **({"vision": True} if m.get("vision") else {}),
                    "active": bool(m["active"]),
                }
                lines.append(f"    - {_flow(entry)}")
    return "\n".join(lines) + "\n"


def _write(config):
    p = path()
    directory = os.path.dirname(os.path.abspath(p))
    fd, tmp = tempfile.mkstemp(prefix=".routing-", suffix=".yaml", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(_to_yaml(config))
        os.chmod(tmp, 0o664)
        os.replace(tmp, p)  # remplacement atomique : jamais de fichier à moitié écrit
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    with _lock:
        _cache.update(path=p, mtime=os.path.getmtime(p), config=config)


def save(rules=None, default=None, fallback=None, budget=None):
    """Met à jour les règles de routage et le budget (les paniers sont conservés)."""
    with _lock:
        current = read()
        raw = {
            "rules": current["rules"] if rules is None else rules,
            "default": current["default"] if default is None else default,
            "fallback": current["fallback"] if fallback is None else fallback,
            "budget": current["budget"] if budget is None else budget,
            "baskets": current["baskets"],
        }
        config = validate(raw)
        _write(config)
        return config


def models_as_baskets():
    out = {b: [] for b in BASKETS}
    for m in AIModel.objects.order_by("basket", "priority", "id"):
        out[m.basket].append(
            {
                "name": m.name, "cost_in": m.cost_in, "cost_out": m.cost_out, "priority": m.priority,
                "num_ctx": m.context_length, "vision": m.vision, "active": m.active,
            }
        )
    return out


def export_models():
    """Après une modification des paniers dans l'interface : réécrit la section `baskets` depuis la base."""
    with _lock:
        config = dict(read(sync=False))
        config["baskets"] = models_as_baskets()
        _write(validate(config))


def reset_cache():
    with _lock:
        _cache.update(path=None, mtime=None, config=None)
