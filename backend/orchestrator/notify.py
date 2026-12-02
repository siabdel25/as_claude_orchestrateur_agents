"""Diffusion des changements d'état vers les navigateurs (groupe WebSocket de la mission).

Appelé depuis les services et les tâches Celery après chaque changement. Une panne de la
couche de diffusion ne doit pas faire échouer l'exécution : elle est journalisée, et
l'interface se resynchronise par l'API REST à la reconnexion.
"""
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from .consumers import group_name
from .costs import mission_spent, money
from .models import Mission, SubTask

log = logging.getLogger("orchestrator")


def mission_summary(m):
    return {
        "id": m.pk,
        "status": m.status,
        "error": m.error,
        "claude_cost": str(m.claude_cost),
        "spent_usd": money(mission_spent(m)),
        "budget_usd": str(m.budget_usd),
    }


def _send(mission_id, data):
    try:
        layer = get_channel_layer()
        if layer is not None:
            async_to_sync(layer.group_send)(group_name(mission_id), {"type": "mission.event", "data": data})
    except Exception:  # la diffusion est best-effort, l'état fait foi en base
        log.warning("Diffusion WebSocket impossible pour la mission %s", mission_id, exc_info=True)


def push_subtask(subtask_id):
    from .serializers import SubTaskSerializer

    st = SubTask.objects.select_related("model", "mission").filter(pk=subtask_id).first()
    if st is None:
        return
    _send(st.mission_id, {"event": "subtask", "subtask": SubTaskSerializer(st).data, "mission": mission_summary(st.mission)})


def push_mission(mission_id, reload=False):
    """reload=True : la liste des sous-tâches a changé (nouveau plan), le client recharge la mission."""
    m = Mission.objects.filter(pk=mission_id).first()
    if m is None:
        return
    _send(mission_id, {"event": "mission", "mission": mission_summary(m), "reload": reload})
