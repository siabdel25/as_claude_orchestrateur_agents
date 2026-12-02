import pytest
from asgiref.sync import sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator

from harness.asgi import application
from orchestrator import notify, services
from orchestrator.models import MissionStatus, SubTaskStatus


async def connect(mission_id):
    comm = WebsocketCommunicator(application, f"/ws/missions/{mission_id}/", headers=[(b"origin", b"http://localhost")])
    connected, _ = await comm.connect()
    assert connected
    return comm


@pytest.mark.django_db(transaction=True)
async def test_websocket_receives_subtask_updates(baskets, mission, make_subtask, llm):
    st = await sync_to_async(make_subtask)(kind="tests")
    comm = await connect(mission.pk)
    llm.push("local", "résultat")
    await sync_to_async(services.execute_subtask)(st)
    first = await comm.receive_json_from(timeout=2)
    second = await comm.receive_json_from(timeout=2)
    assert first["event"] == "subtask" and first["subtask"]["status"] == SubTaskStatus.RUNNING
    assert second["subtask"]["status"] == SubTaskStatus.TO_REVIEW
    assert second["subtask"]["result"] == "résultat" and second["mission"]["id"] == mission.pk
    await comm.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_websocket_mission_reload_after_plan(baskets, mission, llm):
    from .test_services import PLAN

    comm = await connect(mission.pk)
    llm.push("claude", PLAN)
    await sync_to_async(services.plan_mission)(mission)
    planning = await comm.receive_json_from(timeout=2)
    planned = await comm.receive_json_from(timeout=2)
    assert planning["mission"]["status"] == MissionStatus.PLANNING and planning["reload"] is False
    assert planned["mission"]["status"] == MissionStatus.PLANNED and planned["reload"] is True
    await comm.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_other_missions_not_received(baskets, mission, make_subtask):
    comm = await connect(mission.pk + 1)
    st = await sync_to_async(make_subtask)()
    await sync_to_async(notify.push_subtask)(st.pk)
    assert await comm.receive_nothing(timeout=0.2)
    await comm.disconnect()


async def test_foreign_origin_rejected():
    comm = WebsocketCommunicator(application, "/ws/missions/1/", headers=[(b"origin", b"http://evil.example")])
    connected, _ = await comm.connect()
    assert not connected


def test_notify_failure_does_not_break_execution(baskets, make_subtask, llm, mocker):
    layer = get_channel_layer()
    mocker.patch.object(layer, "group_send", side_effect=ConnectionError("redis down"))
    llm.push("local", "ok")
    st = services.execute_subtask(make_subtask())
    assert st.status == SubTaskStatus.TO_REVIEW


def test_redis_channel_layer_socket_timeout_exceeds_blocking_read():
    from channels_redis.core import RedisChannelLayer

    from harness.settings.base import channel_layers

    assert channel_layers("")["default"]["BACKEND"].endswith("InMemoryChannelLayer")
    host = channel_layers("redis://redis:6379/1")["default"]["CONFIG"]["hosts"][0]
    assert host["address"] == "redis://redis:6379/1"
    assert host["socket_timeout"] > RedisChannelLayer.brpop_timeout
