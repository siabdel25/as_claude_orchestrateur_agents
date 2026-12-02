from decimal import Decimal

import httpx
from rest_framework.test import APIClient

from orchestrator import dashboard
from orchestrator.models import MissionStatus


def test_gpu_state_reads_ollama_ps(mocker, settings):
    settings.OLLAMA_URL = "http://host.docker.internal:11434/v1"
    get = mocker.patch(
        "orchestrator.dashboard.httpx.get",
        return_value=httpx.Response(
            200,
            json={"models": [{"name": "qwen3.5:9b", "size_vram": 7 * 1024 * 1024 * 1024, "expires_at": "x"}]},
            request=httpx.Request("GET", "http://x"),
        ),
    )
    state = dashboard.gpu_state()
    assert get.call_args.args[0] == "http://host.docker.internal:11434/api/ps"
    assert state["ollama"] == "ok" and state["vram_used_mb"] == 7168 and state["loaded"][0]["name"] == "qwen3.5:9b"


def test_gpu_state_when_ollama_down(mocker):
    mocker.patch("orchestrator.dashboard.httpx.get", side_effect=httpx.ConnectError("refused"))
    state = dashboard.gpu_state()
    assert state["ollama"] == "unreachable" and state["loaded"] == []


def test_dashboard_endpoint(baskets, mission, make_subtask, mocker):
    from datetime import timedelta

    from django.utils import timezone

    from orchestrator.models import CallLog

    mocker.patch("orchestrator.dashboard.gpu_state", return_value={"ollama": "ok"})
    mission.status = MissionStatus.RUNNING
    mission.save()
    make_subtask(model=baskets["cloud"], status="done")
    make_subtask(model=baskets["local"])

    def call(model, amount, **kw):
        return CallLog.objects.create(mission=mission, role="exec", model=model, model_name=model.name,
                                      basket=model.basket, prompt="p", cost_usd=Decimal(amount), **kw)

    call(baskets["claude"], "0.5")
    call(baskets["cloud"], "0.25")
    call(baskets["local"], "0")
    old = call(baskets["cloud"], "9")
    CallLog.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=2))

    data = APIClient().get("/api/dashboard/").json()
    assert data["counts"] == {"running": 1}
    assert data["spent_today"] == {"claude": "0.500000", "cloud": "0.250000", "local": "0.000000", "tool": "0.000000",
                                   "total": "0.750000"}
    assert data["active"][0]["subtasks"] == 2 and data["active"][0]["done"] == 1
    assert data["active"][0]["spent_usd"] == "9.750000"
