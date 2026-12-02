"""Tâches Celery.

Deux files :
- `gpu`    : tâches dont le premier exécutant est local (Ollama, puis ComfyUI). Worker lancé avec --concurrency=1.
- `celery` : planification, relectures, et sous-tâches cloud ou Claude (en parallèle).
"""
from celery import shared_task

from . import router, services
from .models import Basket, Mission, SubTask, SubTaskStatus

GPU_QUEUE = "gpu"
DEFAULT_QUEUE = "celery"


def queue_for(st):
    models = router.candidates(st)
    return GPU_QUEUE if models and models[0].basket == Basket.LOCAL else DEFAULT_QUEUE


def dispatch(st):
    SubTask.objects.filter(pk=st.pk, status=SubTaskStatus.PENDING).update(status=SubTaskStatus.QUEUED)
    run_subtask.apply_async(args=[st.pk], queue=queue_for(st))


@shared_task
def plan_mission(mission_id):
    services.plan_mission(Mission.objects.get(pk=mission_id))


@shared_task
def run_subtask(subtask_id):
    st = services.execute_subtask(SubTask.objects.select_related("model").get(pk=subtask_id))
    if st.status == SubTaskStatus.TO_REVIEW:
        review_subtask.apply_async(args=[st.pk], queue=DEFAULT_QUEUE)
    else:
        services.finish_mission_if_complete(st.mission_id)


@shared_task
def review_subtask(subtask_id):
    st = SubTask.objects.select_related("model").get(pk=subtask_id)
    if services.review_subtask(st) == services.REDO:
        st.refresh_from_db()
        dispatch(st)
    else:
        services.finish_mission_if_complete(st.mission_id)
