"""Missions de référence : jeux de missions types par domaine, exécutés et notés pour comparer modèles et routage.

Un cas = `config/benchmarks/<domaine>/<cas>/case.yaml` + `input/` (fichiers fixes) + le résultat attendu.
- `expected.type: json` : le fichier produit (`output`) est comparé champ par champ à `file` (appariement par `key`).
- `expected.type: text` : Claude note le livrable de 0 à 10 selon `criteria` (sans Claude : pas de note).
- `plan` (facultatif) : plan fixe, pour mesurer les modèles et outils sans la variabilité du planificateur.
"""
import json
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

import yaml
from django.conf import settings
from django.contrib.auth import get_user_model

from . import agents, artifacts, connectors, router, services
from .calllog import logged_call
from .costs import mission_spent
from .models import BenchmarkRun, CallLog, CallRole, Client, Domain, Mission, MissionStatus, SubTask
from .planning import PlanError, extract_json, parse_plan

GRADE_SCHEMA = {
    "type": "object",
    "properties": {"score": {"type": "integer"}, "justification": {"type": "string"}},
    "required": ["score", "justification"],
    "additionalProperties": False,
}


def root():
    return Path(settings.BENCHMARKS_DIR)


@dataclass
class Case:
    domain: str
    name: str
    path: Path
    data: dict


def load_cases(domain, name=None):
    base = root() / domain
    if not base.is_dir():
        raise ValueError(f"Aucune mission de référence pour le domaine « {domain} » ({base})")
    cases = []
    for f in sorted(base.glob("*/case.yaml")):
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        case = Case(domain, str(data.get("name") or f.parent.name), f.parent, data)
        if name is None or case.name == name:
            cases.append(case)
    if not cases:
        raise ValueError(f"Cas introuvable : {domain}/{name}" if name else f"Aucun cas dans {base}")
    return cases


# --- Notation JSON --------------------------------------------------------

def _number(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        s = re.sub(r"[\s  €]|EUR", "", v, flags=re.I).replace(",", ".")
        try:
            return float(s)
        except ValueError:
            return None
    return None


def _text(v):
    s = re.sub(r"\s+", " ", str(v)).strip().casefold()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)  # date ISO -> JJ/MM/AAAA
    return f"{m[3]}/{m[2]}/{m[1]}" if m else s


def same(expected, produced):
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        n = _number(produced)
        return n is not None and abs(n - float(expected)) <= 0.01
    return produced is not None and _text(expected) == _text(produced)


def records(data):
    """Liste d'enregistrements dans un JSON produit : liste, ou première liste de dicts trouvée dans un objet."""
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for v in data.values():
            if isinstance(v, list) and v and all(isinstance(r, dict) for r in v):
                return v
        return [data]
    return []


def score_json(expected, produced, key):
    """Part des champs attendus correctement restitués (0 à 1) et détail des écarts."""
    found = {_text(r.get(key)): r for r in records(produced) if r.get(key) is not None}
    total = ok = 0
    errors = []
    for exp in expected:
        rec = found.get(_text(exp[key]))
        for field, value in exp.items():
            total += 1
            got = rec.get(field) if rec else None
            if rec is not None and same(value, got):
                ok += 1
            else:
                errors.append({"record": exp[key], "field": field, "expected": value,
                               "got": got if rec else "(enregistrement absent)"})
    return (ok / total if total else 0.0), {"fields": total, "correct": ok, "errors": errors[:50]}


def produced_file(mission, name):
    """Fichier produit : dans output/ (mission validée), sinon dans work/<ref>/."""
    base = artifacts.mission_dir(mission.pk)
    for area in ("output", "work"):
        hits = sorted((base / area).rglob(name)) if (base / area).is_dir() else []
        if hits:
            return hits[0]
    return None


def grade_text(case, mission):
    lead = router.lead_model()
    res, _, _ = logged_call(
        mission_id=mission.pk, role=CallRole.GRADE, model=lead,
        system="Tu notes le livrable d'une mission de référence de 0 à 10 selon les critères donnés. Sois exigeant et factuel.",
        prompt=f"Mission :\n{mission.prompt}\n\nCritères :\n{case.data['expected'].get('criteria', '')}\n\n"
               f"Livrable :\n{mission.result}",
        json_schema=GRADE_SCHEMA,
    )
    data = extract_json(res.text)
    return max(0, min(10, int(data["score"]))) / 10, {"justification": data.get("justification", "")}


def grade(case, mission):
    exp = case.data.get("expected") or {}
    if exp.get("type") == "json":
        expected = json.loads((case.path / exp["file"]).read_text(encoding="utf-8"))
        f = produced_file(mission, exp["output"])
        if f is None:
            return 0.0, {"error": f"Fichier {exp['output']} non produit"}
        try:
            produced = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            try:
                produced = extract_json(f.read_text(encoding="utf-8"))
            except ValueError:
                return 0.0, {"error": f"{exp['output']} n'est pas du JSON valide"}
        return score_json(expected, produced, exp["key"])
    if exp.get("type") == "text":
        try:
            return grade_text(case, mission)
        except (connectors.ConnectorError, router.RoutingError, PlanError, KeyError, ValueError) as e:
            return None, {"error": f"Notation par Claude impossible : {e}"}
    return None, {"error": "Type de résultat attendu inconnu"}


# --- Exécution ----------------------------------------------------------

def default_owner():
    return get_user_model().objects.filter(is_superuser=True).order_by("id").first()


def prepare(case, owner):
    domain = Domain.objects.filter(slug=case.domain, active=True).first()
    client, _ = Client.objects.get_or_create(slug="benchmark", defaults={"name": "Missions de référence"})
    mission = Mission.objects.create(
        prompt=f"[Référence {case.domain}/{case.name}] {case.data.get('prompt', '').strip()}",
        budget_usd=case.data.get("budget_usd", 2), domain=domain, client=client, owner=owner,
    )
    target = artifacts.area(mission.pk, "input")
    src = case.path / "input"
    for f in sorted(src.iterdir()) if src.is_dir() else []:
        if f.is_file():
            shutil.copy2(f, target / f.name)
    return mission


def apply_fixed_plan(case, mission):
    plan = parse_plan(json.dumps(case.data["plan"]))
    SubTask.objects.bulk_create(
        SubTask(mission=mission, position=i, agent=agents.for_kind(st["kind"], mission.domain), **st)
        for i, st in enumerate(plan)
    )
    mission.plan = plan
    mission.status = MissionStatus.PLANNED
    mission.save(update_fields=["plan", "status", "updated_at"])


def run_case(case, owner=None, review=True, use_planner=False):
    owner = owner or default_owner()
    mission = prepare(case, owner)
    fixed = bool(case.data.get("plan")) and not use_planner
    started = time.monotonic()
    error = ""
    if fixed:
        apply_fixed_plan(case, mission)
    else:
        services.plan_mission(mission)
        mission.refresh_from_db()
    if mission.status == MissionStatus.PLANNED:
        services.run_mission_sequential(mission, review=review)
    mission.refresh_from_db()
    if mission.status != MissionStatus.DONE:
        error = mission.error or "Mission non terminée"
    score, details = grade(case, mission)
    used = {
        st.ref: [c.model_name for c in CallLog.objects.filter(subtask=st, ok=True).order_by("id")
                 if c.role in (CallRole.EXEC, CallRole.TAKEOVER)][-1:]
        for st in mission.subtasks.order_by("position")
    }
    return BenchmarkRun.objects.create(
        domain=case.domain, case=case.name, mission=mission, ok=mission.status == MissionStatus.DONE,
        score=score, cost_usd=mission_spent(mission), duration_s=round(time.monotonic() - started, 1),
        corrections=sum(mission.subtasks.values_list("attempts", flat=True)), review=review, fixed_plan=fixed,
        config={ref: (m[0] if m else None) for ref, m in used.items()}, details=details, error=error[:2000],
    )


def previous(run):
    return (BenchmarkRun.objects.filter(domain=run.domain, case=run.case, created_at__lt=run.created_at)
            .exclude(pk=run.pk).order_by("-created_at").first())
