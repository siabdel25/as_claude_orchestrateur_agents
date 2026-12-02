"""Logique métier synchrone, partagée par les tâches Celery et la ligne de commande."""
import logging

from django.conf import settings
from django.db import transaction
from django.db.models import F

from . import connectors, notify, prompts, router
from .costs import cost
from .models import TERMINAL_STATUSES, Basket, Mission, MissionStatus, SubTask, SubTaskStatus
from .planning import PLAN_SCHEMA, REVIEW_SCHEMA, PlanError, parse_plan, parse_review

log = logging.getLogger("orchestrator")

# Résultats possibles d'une relecture
OK, REDO, TAKEOVER = "ok", "redo", "takeover"


def _add_claude_cost(mission_id, model, res):
    Mission.objects.filter(pk=mission_id).update(claude_cost=F("claude_cost") + cost(model, res.tokens_in, res.tokens_out))


# --- Planification ------------------------------------------------------

def plan_mission(mission):
    """Demande le plan à Claude et crée les sous-tâches. La mission passe en `planned` (à valider)."""
    Mission.objects.filter(pk=mission.pk).update(status=MissionStatus.PLANNING, error="")
    notify.push_mission(mission.pk)
    lead = router.lead_model()
    kinds = set(router.load_rules()["rules"]) | {"other"}
    try:
        res = connectors.call(
            Basket.CLAUDE,
            lead.name,
            prompts.planner_system(kinds, settings.MAX_SUBTASKS),
            mission.prompt,
            json_schema=PLAN_SCHEMA,
            effort=settings.CLAUDE_PLAN_EFFORT,
        )
    except connectors.ConnectorError as e:
        return _fail_mission(mission, f"Planification impossible : {e}")
    _add_claude_cost(mission.pk, lead, res)
    try:
        plan = parse_plan(res.text)
    except PlanError as e:
        return _fail_mission(mission, f"Plan invalide : {e}")

    with transaction.atomic():
        mission.refresh_from_db()
        mission.subtasks.all().delete()
        SubTask.objects.bulk_create(SubTask(mission=mission, position=i, **st) for i, st in enumerate(plan))
        mission.plan = plan
        mission.status = MissionStatus.PLANNED
        mission.error = ""
        mission.save(update_fields=["plan", "status", "error", "updated_at"])
    notify.push_mission(mission.pk, reload=True)
    log.info("Mission %s planifiée : %d sous-tâches", mission.pk, len(plan))
    return mission


def _fail_mission(mission, message):
    log.warning("Mission %s : %s", mission.pk, message)
    mission.refresh_from_db()
    mission.status = MissionStatus.FAILED
    mission.error = message
    mission.save(update_fields=["status", "error", "updated_at"])
    notify.push_mission(mission.pk, reload=True)
    return mission


# --- Exécution ----------------------------------------------------------

def claim(subtask_id, resume=False):
    """Passe la sous-tâche en `running` si elle attend encore. Évite les doubles exécutions.

    resume=True (tâche redistribuée après l'arrêt d'un worker) autorise la reprise d'une sous-tâche restée `running`.
    """
    allowed = [SubTaskStatus.PENDING, SubTaskStatus.QUEUED] + ([SubTaskStatus.RUNNING] if resume else [])
    n = SubTask.objects.filter(pk=subtask_id, status__in=allowed).update(status=SubTaskStatus.RUNNING)
    return n == 1


def execute_subtask(st, resume=False):
    """Essaie les modèles candidats dans l'ordre de repli. Termine en `to_review` ou `failed`."""
    if not claim(st.pk, resume=resume):
        st.refresh_from_db()
        return st
    st.refresh_from_db()
    notify.push_subtask(st.pk)
    prompt = prompts.execution_prompt(st)
    errors = []
    for model in router.candidates(st):
        try:
            res = connectors.call(model.basket, model.name, prompts.EXECUTOR, prompt)
        except connectors.ConnectorError as e:
            log.warning("Sous-tâche %s : échec sur %s (%s), repli", st.pk, model, e)
            errors.append(f"{model}: {e}")
            continue
        st.model = model
        st.result = res.text
        st.tokens_in += res.tokens_in
        st.tokens_out += res.tokens_out
        st.cost_usd += cost(model, res.tokens_in, res.tokens_out)
        st.error = ""
        # Un résultat produit par Claude lui-même n'a pas besoin d'être relu par Claude.
        st.status = SubTaskStatus.DONE if model.basket == Basket.CLAUDE else SubTaskStatus.TO_REVIEW
        st.save()
        notify.push_subtask(st.pk)
        return st
    st.status = SubTaskStatus.FAILED
    st.error = "\n".join(errors) or "Aucun modèle disponible pour cette sous-tâche"
    st.save()
    notify.push_subtask(st.pk)
    return st


# --- Relecture ----------------------------------------------------------

def review_subtask(st):
    """Claude relit : ok -> done ; redo -> pending (au plus MAX_REDO fois) ; sinon Claude reprend la tâche."""
    st.refresh_from_db()
    if st.status != SubTaskStatus.TO_REVIEW:
        return None
    try:
        return _review(st)
    finally:
        notify.push_subtask(st.pk)


def _review(st):
    lead = router.lead_model()
    try:
        res = connectors.call(
            Basket.CLAUDE,
            lead.name,
            prompts.REVIEWER,
            prompts.review_prompt(st),
            json_schema=REVIEW_SCHEMA,
            effort=settings.CLAUDE_REVIEW_EFFORT,
        )
        _add_claude_cost(st.mission_id, lead, res)
        review = parse_review(res.text)
    except (connectors.ConnectorError, PlanError) as e:
        st.status = SubTaskStatus.FAILED
        st.error = f"Relecture impossible : {e}"
        st.save()
        return None

    if review["verdict"] == OK:
        st.status = SubTaskStatus.DONE
        st.feedback = ""
        st.save()
        return OK

    if review["verdict"] == REDO and st.attempts < settings.MAX_REDO:
        st.attempts += 1
        st.feedback = review["feedback"]
        st.status = SubTaskStatus.PENDING
        st.save()
        return REDO

    # takeover explicite, ou trop de corrections : Claude reprend lui-même.
    if review["feedback"]:
        st.feedback = review["feedback"]
    if review["verdict"] == TAKEOVER and review["final"]:
        st.result = review["final"]
    else:
        try:
            res = connectors.call(Basket.CLAUDE, lead.name, prompts.TAKEOVER, prompts.takeover_prompt(st))
        except connectors.ConnectorError as e:
            st.status = SubTaskStatus.FAILED
            st.error = f"Reprise par Claude impossible : {e}"
            st.save()
            return None
        st.result = res.text
        st.tokens_in += res.tokens_in
        st.tokens_out += res.tokens_out
        st.cost_usd += cost(lead, res.tokens_in, res.tokens_out)
    st.model = lead
    st.status = SubTaskStatus.DONE
    st.save()
    return TAKEOVER


# --- Fin de mission -----------------------------------------------------

def finish_mission_if_complete(mission_id):
    statuses = set(SubTask.objects.filter(mission_id=mission_id).values_list("status", flat=True))
    if not statuses or not statuses <= TERMINAL_STATUSES:
        return False
    ok = statuses <= {SubTaskStatus.DONE, SubTaskStatus.REJECTED}
    Mission.objects.filter(pk=mission_id, status=MissionStatus.RUNNING).update(
        status=MissionStatus.DONE if ok else MissionStatus.FAILED
    )
    notify.push_mission(mission_id)
    return True


def start_mission(mission):
    """Validation du plan par l'utilisateur."""
    if mission.status != MissionStatus.PLANNED:
        raise ValueError(f"La mission doit être en statut 'planned' (actuel : {mission.status})")
    mission.status = MissionStatus.RUNNING
    mission.save(update_fields=["status", "updated_at"])
    notify.push_mission(mission.pk)


def run_mission_sequential(mission, on_step=None):
    """Exécution séquentielle (ligne de commande) : exécution puis relecture, sous-tâche par sous-tâche."""
    start_mission(mission)
    for st in mission.subtasks.order_by("position", "id"):
        while True:
            execute_subtask(st)
            if on_step:
                on_step(st, "exec")
            if st.status != SubTaskStatus.TO_REVIEW:
                break
            verdict = review_subtask(st)
            st.refresh_from_db()
            if on_step:
                on_step(st, verdict or "review_failed")
            if verdict != REDO:
                break
    finish_mission_if_complete(mission.pk)
    mission.refresh_from_db()
    return mission
