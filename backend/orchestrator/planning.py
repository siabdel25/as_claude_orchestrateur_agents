"""Lecture et validation des réponses JSON de Claude (plan et relecture)."""
import json
import re

from django.conf import settings

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
_REF = re.compile(r"^[A-Za-z0-9_-]{1,50}$")
_KIND = re.compile(r"[^a-z0-9_]+")

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "subtasks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ref": {"type": "string"},
                    "kind": {"type": "string"},
                    "instruction": {"type": "string"},
                    "acceptance": {"type": "string"},
                    "sensitive": {"type": "boolean"},
                    "depends_on": {"type": "array", "items": {"type": "string"}},
                    "inputs": {"type": "array", "items": {"type": "string"}},
                    "outputs": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["ref", "kind", "instruction", "acceptance", "sensitive", "depends_on", "inputs", "outputs"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["subtasks"],
    "additionalProperties": False,
}

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["ok", "redo", "takeover"]},
        "feedback": {"type": "string"},
        "final": {"type": "string"},
    },
    "required": ["verdict", "feedback", "final"],
    "additionalProperties": False,
}


class PlanError(ValueError):
    pass


def extract_json(text):
    """Accepte du JSON nu, entouré de ``` ou précédé de texte."""
    s = _FENCE.sub("", text.strip()).strip()
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    starts = [i for i in (s.find("{"), s.find("[")) if i >= 0]
    if starts:
        try:
            obj, _ = json.JSONDecoder().raw_decode(s[min(starts):])
            return obj
        except json.JSONDecodeError:
            pass
    raise PlanError("La réponse n'est pas du JSON valide")


def normalize_kind(kind):
    k = _KIND.sub("_", str(kind).strip().lower()).strip("_")
    return k[:50] or "other"


def parse_plan(text):
    data = extract_json(text)
    items = data.get("subtasks") if isinstance(data, dict) else data
    if not isinstance(items, list) or not items:
        raise PlanError("Le plan doit contenir au moins une sous-tâche")
    if len(items) > settings.MAX_SUBTASKS:
        raise PlanError(f"Plan trop long : {len(items)} sous-tâches (max {settings.MAX_SUBTASKS})")

    plan, refs = [], set()
    for i, raw in enumerate(items, start=1):
        if not isinstance(raw, dict):
            raise PlanError(f"Sous-tâche {i} : objet attendu")
        ref = str(raw.get("ref") or f"t{i}").strip()
        if not _REF.match(ref):
            raise PlanError(f"Sous-tâche {i} : identifiant invalide '{ref}'")
        if ref in refs:
            raise PlanError(f"Identifiant en double : '{ref}'")
        instruction = str(raw.get("instruction") or "").strip()
        if not instruction:
            raise PlanError(f"Sous-tâche '{ref}' : consigne vide")
        depends = raw.get("depends_on") or []
        if not isinstance(depends, list):
            raise PlanError(f"Sous-tâche '{ref}' : depends_on doit être une liste")
        refs.add(ref)
        plan.append(
            {
                "ref": ref,
                "kind": normalize_kind(raw.get("kind") or "other"),
                "instruction": instruction,
                "acceptance": str(raw.get("acceptance") or "").strip(),
                "sensitive": bool(raw.get("sensitive", False)),
                "depends_on": [str(d) for d in depends],
                "inputs": clean_inputs(raw.get("inputs")),
                "outputs": clean_outputs(raw.get("outputs")),
            }
        )
    for st in plan:
        unknown = set(st["depends_on"]) - refs
        if unknown:
            raise PlanError(f"Sous-tâche '{st['ref']}' dépend d'identifiants inconnus : {sorted(unknown)}")
        if st["ref"] in st["depends_on"]:
            raise PlanError(f"Sous-tâche '{st['ref']}' dépend d'elle-même")
    cycle = find_cycle({st["ref"]: st["depends_on"] for st in plan})
    if cycle:
        raise PlanError(f"Dépendances circulaires : {' -> '.join(cycle)}")
    return plan


def clean_inputs(values):
    """Chemins relatifs à la mission (input/… ou work/…), sans remontée ; les autres sont ignorés.
    Les jokers (`input/*.pdf`) sont permis ; un nom type `<nom_pdf>` est lu comme un joker."""
    out = []
    for v in values or []:
        p = re.sub(r"<[^<>/]*>", "*", str(v).strip()).lstrip("./")
        if p.split("/", 1)[0] in ("input", "work") and ".." not in p.split("/") and p not in out:
            out.append(p)
    return out


def clean_outputs(values):
    """Noms de fichiers simples (sans dossier). Un nom à trous (`<nom_pdf>.txt`, `*.json`) n'est pas un fichier : écarté."""
    out = []
    for v in values or []:
        name = str(v).strip().replace("\\", "/").split("/")[-1]
        if name and name not in (".", "..") and name not in out and not re.search(r"[<>*?{}]", name):
            out.append(name[:120])
    return out


def find_cycle(graph):
    """Renvoie un cycle (liste de refs) dans le graphe ref -> dépendances, ou None."""
    state, stack = {}, []

    def visit(node):
        state[node] = 1
        stack.append(node)
        for dep in graph.get(node, []):
            if state.get(dep) == 1:
                return stack[stack.index(dep):] + [dep]
            if dep not in state:
                found = visit(dep)
                if found:
                    return found
        state[node] = 2
        stack.pop()
        return None

    for node in graph:
        if node not in state:
            found = visit(node)
            if found:
                return found
    return None


def parse_review(text):
    data = extract_json(text)
    if not isinstance(data, dict) or data.get("verdict") not in ("ok", "redo", "takeover"):
        raise PlanError("Verdict de relecture invalide")
    return {
        "verdict": data["verdict"],
        "feedback": str(data.get("feedback") or "").strip(),
        "final": str(data.get("final") or "").strip(),
    }
