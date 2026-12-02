"""Tâches Celery.

Deux files :
- `gpu`    : tâches dont le premier exécutant est local (Ollama, puis ComfyUI). Worker lancé avec --concurrency=1.
- `celery` : planification, relectures, et sous-tâches cloud ou Claude (en parallèle).
"""
import logging
from contextlib import contextmanager

from celery import shared_task

from . import notify, router, services
from .models import TERMINAL_STATUSES, Basket, Mission, SubTask, SubTaskStatus

log = logging.getLogger("orchestrator")

GPU_QUEUE = "gpu"
DEFAULT_QUEUE = "celery"


def queue_for(st):
    """File `gpu` si le premier exécutant est local (Ollama, ComfyUI) ; sinon `celery` (outils, cloud, Claude)."""
    models = router.candidates(st)
    return GPU_QUEUE if models and models[0].basket == Basket.LOCAL else DEFAULT_QUEUE


def dispatch(st):
    """Met une sous-tâche en file. Renvoie False si elle n'était plus en attente (déjà lancée ailleurs)."""
    if not SubTask.objects.filter(pk=st.pk, status=SubTaskStatus.PENDING).update(status=SubTaskStatus.QUEUED):
        return False
    notify.push_subtask(st.pk)
    run_subtask.apply_async(args=[st.pk], queue=queue_for(st))
    return True


def advance(mission_id):
    """Lance toutes les sous-tâches prêtes (dépendances validées) ; sinon conclut ou fait assembler la mission.

    Les sous-tâches cloud et Claude partent en parallèle ; les locales s'alignent une à une dans la file `gpu`.
    """
    launched = [st for st in services.ready_subtasks(mission_id) if dispatch(st)]
    if launched:
        return launched
    if services.finish_mission_if_complete(mission_id) == "assemble":
        assemble_mission.apply_async(args=[mission_id], queue=DEFAULT_QUEUE)
    return []


def relaunch(st, stage):
    """Après une relance manuelle : nouvelle relecture si un résultat existe, sinon nouvelle exécution."""
    if stage == "review":
        review_subtask.apply_async(args=[st.pk], queue=DEFAULT_QUEUE)
    else:
        dispatch(st)


@contextmanager
def fail_safe(subtask_id):
    """Une erreur inattendue ne doit pas laisser la sous-tâche bloquée en 'running' : on la marque en échec puis on relance."""
    try:
        yield
    except Exception as e:
        log.exception("Erreur inattendue sur la sous-tâche %s", subtask_id)
        SubTask.objects.filter(pk=subtask_id).exclude(status__in=TERMINAL_STATUSES).update(
            status=SubTaskStatus.FAILED, error=f"Erreur interne : {e.__class__.__name__}: {e}"[:2000]
        )
        notify.push_subtask(subtask_id)
        st = SubTask.objects.filter(pk=subtask_id).first()
        if st:
            advance(st.mission_id)
        raise


@shared_task
def plan_mission(mission_id):
    services.plan_mission(Mission.objects.get(pk=mission_id))


@shared_task(bind=True)
def run_subtask(self, subtask_id):
    # Avec acks_late, une tâche interrompue (worker arrêté) est redistribuée : elle peut reprendre sa sous-tâche.
    resume = bool((self.request.delivery_info or {}).get("redelivered"))
    with fail_safe(subtask_id):
        st = services.execute_subtask(
            SubTask.objects.select_related("model", "agent").get(pk=subtask_id), resume=resume
        )
    if st.status == SubTaskStatus.TO_REVIEW:
        review_subtask.apply_async(args=[st.pk], queue=DEFAULT_QUEUE)
    else:
        advance(st.mission_id)


@shared_task
def review_subtask(subtask_id):
    st = SubTask.objects.select_related("model", "agent").get(pk=subtask_id)
    with fail_safe(subtask_id):
        services.review_subtask(st)
    advance(st.mission_id)  # relance une correction demandée, lance les sous-tâches débloquées, ou conclut


@shared_task
def assemble_mission(mission_id):
    services.assemble_mission(mission_id)
