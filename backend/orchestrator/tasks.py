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
    models = router.candidates(st)
    return GPU_QUEUE if models and models[0].basket == Basket.LOCAL else DEFAULT_QUEUE


def dispatch(st):
    SubTask.objects.filter(pk=st.pk, status=SubTaskStatus.PENDING).update(status=SubTaskStatus.QUEUED)
    notify.push_subtask(st.pk)
    run_subtask.apply_async(args=[st.pk], queue=queue_for(st))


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
            services.finish_mission_if_complete(st.mission_id)
        raise


@shared_task
def plan_mission(mission_id):
    services.plan_mission(Mission.objects.get(pk=mission_id))


@shared_task(bind=True)
def run_subtask(self, subtask_id):
    # Avec acks_late, une tâche interrompue (worker arrêté) est redistribuée : elle peut reprendre sa sous-tâche.
    resume = bool((self.request.delivery_info or {}).get("redelivered"))
    with fail_safe(subtask_id):
        st = services.execute_subtask(SubTask.objects.select_related("model").get(pk=subtask_id), resume=resume)
    if st.status == SubTaskStatus.TO_REVIEW:
        review_subtask.apply_async(args=[st.pk], queue=DEFAULT_QUEUE)
    else:
        services.finish_mission_if_complete(st.mission_id)


@shared_task
def review_subtask(subtask_id):
    st = SubTask.objects.select_related("model").get(pk=subtask_id)
    with fail_safe(subtask_id):
        verdict = services.review_subtask(st)
    if verdict == services.REDO:
        st.refresh_from_db()
        dispatch(st)
    else:
        services.finish_mission_if_complete(st.mission_id)
