import pytest
from asgiref.sync import sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator

from harness.asgi import application
from orchestrator import notify, services
from orchestrator.models import MissionStatus, SubTaskStatus


def session_cookie(user):
    from django.test import Client

    c = Client()
    c.force_login(user)
    return f"sessionid={c.cookies['sessionid'].value}".encode()


async def open_ws(mission_id, user=None):
    headers = [(b"origin", b"http://localhost")]
    if user is not None:
        headers.append((b"cookie", await sync_to_async(session_cookie)(user)))
    comm = WebsocketCommunicator(application, f"/ws/missions/{mission_id}/", headers=headers)
    connected, code = await comm.connect()
    return comm, connected, code


async def connect(mission_id, user=None):
    from django.contrib.auth import get_user_model

    if user is None:
        user = await sync_to_async(lambda: get_user_model().objects.filter(is_superuser=True).first())()
    comm, connected, _ = await open_ws(mission_id, user)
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
    other = await sync_to_async(type(mission).objects.create)(prompt="autre", owner_id=mission.owner_id)
    comm = await connect(other.pk)
    st = await sync_to_async(make_subtask)()
    await sync_to_async(notify.push_subtask)(st.pk)
    assert await comm.receive_nothing(timeout=0.2)
    await comm.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_websocket_requires_session_and_ownership(mission, user):
    comm, connected, code = await open_ws(mission.pk)  # sans session
    assert not connected and code == 4403
    comm, connected, code = await open_ws(mission.pk, user)  # mission d'un autre utilisateur
    assert not connected and code == 4403
    await sync_to_async(lambda: type(mission).objects.filter(pk=mission.pk).update(owner=user))()
    comm, connected, _ = await open_ws(mission.pk, user)  # sa propre mission
    assert connected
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
