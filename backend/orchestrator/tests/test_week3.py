"""Semaine 3 : configuration YAML <-> base, journal des appels, budget, relance, API de routage, journal, stats."""
import json
import os
from decimal import Decimal

import pytest
import yaml
from rest_framework.test import APIClient

from orchestrator import routing_config, services, stats
from orchestrator.calllog import MASK, logged_call, redact
from orchestrator.connectors import ConnectorError
from orchestrator.costs import mission_spent
from orchestrator.models import AIModel, CallLog, Mission, MissionStatus, SubTaskStatus

from .test_services import OK, PLAN, REDO

BASKETS_YAML = """
baskets:
  claude:
    - {name: claude-opus-5-5, cost_in: 4, cost_out: 20, priority: 10}
  cloud:
    - {name: z-ai/glm-5.3, cost_in: 0.07, cost_out: 1.4, priority: 20}
  local:
    - {name: "qwen3.5:9b", priority: 10}
"""


@pytest.fixture
def api():
    return APIClient()


def touch(path):
    st = path.stat()
    os.utime(path, (st.st_atime, st.st_mtime + 1))


# --- routing.yaml <-> base ----------------------------------------------

def test_file_baskets_synced_to_db(db, routing_file):
    AIModel.objects.create(name="ancien", basket="local")
    routing_file.write_text(routing_file.read_text() + BASKETS_YAML)
    touch(routing_file)
    routing_config.read()
    assert AIModel.objects.get(name="z-ai/glm-5.3").cost_out == Decimal("1.4")
    assert AIModel.objects.get(name="ancien").active is False  # désactivé, pas supprimé


def test_file_edit_by_hand_is_picked_up(db, routing_file):
    routing_file.write_text(routing_file.read_text() + BASKETS_YAML)
    routing_config.read()
    routing_file.write_text(routing_file.read_text().replace("priority: 20", "priority: 5"))
    touch(routing_file)
    routing_config.read()
    assert AIModel.objects.get(name="z-ai/glm-5.3").priority == 5


@pytest.mark.parametrize(
    "extra, message",
    [
        ("baskets: {gpu: []}\n", "clés"),
        ("baskets: {local: [{cost_in: 1}]}\n", "nom"),
        ("baskets: {local: [{name: a}], cloud: [{name: a}]}\n", "deux fois"),
        ("baskets: {local: [{name: a, cost_in: -1}]}\n", "positif"),
        ("baskets: {local: [{name: a, priority: x}]}\n", "priorité"),
    ],
)
def test_invalid_baskets(db, routing_file, extra, message):
    routing_file.write_text(routing_file.read_text() + extra)
    touch(routing_file)
    with pytest.raises(routing_config.ConfigError, match=message):
        routing_config.read()


def test_save_rules_keeps_baskets_and_comments_header(db, routing_file):
    routing_file.write_text(routing_file.read_text() + BASKETS_YAML)
    routing_config.save(rules={"tests": "cloud"}, fallback=["local", "claude"])
    text = routing_file.read_text()
    data = yaml.safe_load(text)
    assert text.startswith("# Configuration du routeur")
    assert data["rules"] == {"tests": "cloud"} and data["fallback"] == ["local", "claude"]
    assert data["baskets"]["cloud"][0]["name"] == "z-ai/glm-5.3"
    assert not [f for f in routing_file.parent.iterdir() if f.name.startswith(".routing-")]  # pas de fichier temporaire


def test_save_invalid_does_not_touch_file(db, routing_file):
    before = routing_file.read_text()
    with pytest.raises(routing_config.ConfigError):
        routing_config.save(default="gpu")
    assert routing_file.read_text() == before


# --- Journal des appels -------------------------------------------------

def test_logged_call_success_and_claude_cost(baskets, mission, llm):
    llm.push("claude", "plan").push("local", "x")
    logged_call(mission_id=mission.pk, role="plan", model=baskets["claude"], system="s", prompt="p")
    logged_call(mission_id=mission.pk, role="exec", model=baskets["local"], system="s", prompt="p")
    mission.refresh_from_db()
    assert CallLog.objects.count() == 2
    assert mission.claude_cost == Decimal("0.014")  # seul le plan Claude compte comme coût d'orchestration
    assert mission_spent(mission) == Decimal("0.014")
    log = CallLog.objects.get(role="plan")
    assert (log.ok, log.tokens_in, log.response, log.model_name) == (True, 1000, "plan", "claude-opus-5-5")


def test_logged_call_failure_is_journaled(baskets, mission, llm, down):
    llm.push("local", down)
    with pytest.raises(ConnectorError):
        logged_call(mission_id=mission.pk, role="exec", model=baskets["local"], system="", prompt="p")
    log = CallLog.objects.get()
    assert log.ok is False and "injoignable" in log.error and log.cost_usd == 0


def test_secrets_never_logged(baskets, mission, llm, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-1234567890")
    assert redact("clé sk-ant-test-1234567890 !") == f"clé {MASK} !"
    llm.push("local", "réponse avec sk-ant-test-1234567890")
    logged_call(mission_id=mission.pk, role="exec", model=baskets["local"], system="", prompt="sk-ant-test-1234567890")
    log = CallLog.objects.get()
    assert "sk-ant" not in log.prompt + log.response


def test_review_logs_verdict_and_reviewed_model(baskets, make_subtask, llm):
    st = make_subtask(status=SubTaskStatus.TO_REVIEW, model=baskets["local"], result="r")
    llm.push("claude", REDO)
    services.review_subtask(st)
    log = CallLog.objects.get(role="review")
    assert (log.verdict, log.reviewed_model_name, log.subtask_id) == ("redo", "qwen3.5:9b", st.pk)


# --- Budget -------------------------------------------------------------

def spend(mission, model, amount):
    CallLog.objects.create(mission=mission, role="exec", model=model, model_name=model.name, basket=model.basket,
                           prompt="x", cost_usd=amount)


def test_over_budget_skips_paid_models_but_local_runs(baskets, mission, make_subtask, llm, down):
    spend(mission, baskets["cloud"], Decimal("1"))
    llm.push("local", "gratuit")
    st = services.execute_subtask(make_subtask(kind="tests"))
    assert st.status == SubTaskStatus.TO_REVIEW  # le local ne consomme pas de budget

    llm.push("local", down)
    st2 = services.execute_subtask(make_subtask(kind="tests"))
    assert st2.status == SubTaskStatus.BUDGET_BLOCKED
    assert llm.baskets_called() == ["local", "local"]  # ni cloud ni Claude appelés


def test_review_blocked_by_budget(baskets, mission, make_subtask, llm):
    spend(mission, baskets["cloud"], Decimal("5"))
    st = make_subtask(status=SubTaskStatus.TO_REVIEW, model=baskets["local"], result="r")
    assert services.review_subtask(st) is None
    st.refresh_from_db()
    assert st.status == SubTaskStatus.BUDGET_BLOCKED and "Budget" in st.error
    assert llm.calls == []


def test_plan_blocked_by_budget(baskets, mission, llm):
    spend(mission, baskets["claude"], Decimal("1"))
    services.plan_mission(mission)
    mission.refresh_from_db()
    assert mission.status == MissionStatus.FAILED and "Budget" in mission.error


# --- Relance ------------------------------------------------------------

def test_retry_goes_back_to_review_when_result_exists(baskets, mission, make_subtask):
    mission.status = MissionStatus.FAILED
    mission.save()
    st = make_subtask(status=SubTaskStatus.BUDGET_BLOCKED, model=baskets["local"], result="r")
    assert services.retry_subtask(st) == "review"
    st.refresh_from_db()
    mission.refresh_from_db()
    assert st.status == SubTaskStatus.TO_REVIEW and mission.status == MissionStatus.RUNNING


def test_retry_reexecutes_without_result(baskets, make_subtask):
    st = make_subtask(status=SubTaskStatus.FAILED)
    assert services.retry_subtask(st) == "execute"
    assert st.status == SubTaskStatus.PENDING


def test_retry_refused_for_done(baskets, make_subtask):
    with pytest.raises(ValueError):
        services.retry_subtask(make_subtask(status=SubTaskStatus.DONE))


@pytest.mark.django_db(transaction=True)
def test_raise_budget_then_retry_failed_via_api(api, baskets, llm, routing_file):
    m = Mission.objects.create(prompt="m", status=MissionStatus.FAILED, budget_usd=Decimal("0.01"))
    st = m.subtasks.create(ref="t1", kind="tests", instruction="i", status=SubTaskStatus.BUDGET_BLOCKED,
                           model=baskets["local"], result="r")
    spend(m, baskets["claude"], Decimal("0.01"))
    assert api.patch(f"/api/missions/{m.pk}/", {"budget_usd": "2"}, format="json").status_code == 200
    llm.push("claude", OK)
    r = api.post(f"/api/missions/{m.pk}/retry_failed/")
    assert r.json() == {"retried": 1}
    st.refresh_from_db()
    m.refresh_from_db()
    assert st.status == SubTaskStatus.DONE and m.status == MissionStatus.DONE


def test_subtask_retry_endpoint_conflict(api, baskets, make_subtask):
    st = make_subtask(status=SubTaskStatus.DONE)
    assert api.post(f"/api/subtasks/{st.pk}/retry/").status_code == 409


def test_mission_prompt_immutable(api, mission):
    r = api.patch(f"/api/missions/{mission.pk}/", {"prompt": "autre"}, format="json")
    assert r.status_code == 400


def test_default_budget_comes_from_routing_file(api, db, routing_file):
    routing_file.write_text(routing_file.read_text().replace("default_mission_usd: 1", "default_mission_usd: 3.5"))
    touch(routing_file)
    r = api.post("/api/missions/", {"prompt": "x"}, format="json")
    assert r.json()["budget_usd"] == "3.50"


# --- API de routage -----------------------------------------------------

def test_routing_get_and_put(api, db, routing_file, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    data = api.get("/api/routing/").json()
    assert data["rules"]["frontend"] == "cloud" and data["writable"] is True
    assert data["providers"] == {"anthropic": False, "openrouter": True, "ollama_url": data["providers"]["ollama_url"]}
    assert "test-openrouter-key" not in json.dumps(data)

    r = api.put("/api/routing/", {"rules": {"Docs": "local", "frontend": "claude"}, "default": "cloud",
                                  "fallback": ["cloud", "claude"], "default_mission_usd": "2"}, format="json")
    assert r.status_code == 200, r.json()
    saved = yaml.safe_load(routing_file.read_text())
    assert saved["rules"] == {"docs": "local", "frontend": "claude"} and saved["default"] == "cloud"
    assert saved["budget"]["default_mission_usd"] == 2.0


@pytest.mark.parametrize(
    "payload",
    [
        {"rules": {"a": "gpu"}, "default": "local", "fallback": ["local"], "default_mission_usd": "1"},
        {"rules": {}, "default": "local", "fallback": ["local", "local"], "default_mission_usd": "1"},
        {"rules": {}, "default": "local", "fallback": [], "default_mission_usd": "1"},
        {"rules": {"a b": "local"}, "default": "local", "fallback": ["local"], "default_mission_usd": "1"},
        {"rules": {}, "default": "local", "fallback": ["local"], "default_mission_usd": "0"},
    ],
)
def test_routing_put_invalid(api, db, routing_file, payload):
    before = routing_file.read_text()
    assert api.put("/api/routing/", payload, format="json").status_code == 400
    assert routing_file.read_text() == before


def test_routing_put_readonly_file(api, db, routing_file):
    os.chmod(routing_file.parent, 0o555)
    try:
        r = api.put("/api/routing/", {"rules": {}, "default": "local", "fallback": ["local"],
                                      "default_mission_usd": "1"}, format="json")
        assert r.status_code == 500 and "Impossible d'écrire" in r.json()["detail"]
    finally:
        os.chmod(routing_file.parent, 0o755)


def test_model_changes_in_ui_are_written_to_file(api, baskets, routing_file):
    r = api.post("/api/models/", {"name": "gemma4:12b", "basket": "local", "priority": 5}, format="json")
    assert r.status_code == 201
    api.patch(f"/api/models/{baskets['cloud'].pk}/", {"active": False}, format="json")
    api.delete(f"/api/models/{baskets['claude'].pk}/")
    data = yaml.safe_load(routing_file.read_text())
    assert [m["name"] for m in data["baskets"]["local"]] == ["gemma4:12b", "qwen3.5:9b"]
    assert data["baskets"]["cloud"][0]["active"] is False
    assert data["baskets"]["claude"] == []
    # Relu par un autre processus : la base reste identique (pas de désactivation parasite).
    routing_config.reset_cache()
    routing_config.read()
    assert AIModel.objects.get(name="gemma4:12b").active is True


# --- Journal (API) ------------------------------------------------------

@pytest.fixture
def journal(baskets, mission, make_subtask):
    st = make_subtask()
    CallLog.objects.create(mission=mission, subtask=st, role="exec", model=baskets["local"], model_name="qwen3.5:9b",
                           basket="local", prompt="Résume le journal " * 20, response="ok", duration_ms=1200)
    CallLog.objects.create(mission=mission, subtask=st, role="review", model=baskets["claude"],
                           model_name="claude-opus-5-5", basket="claude", prompt="relis", response='{"verdict":"redo"}',
                           cost_usd=Decimal("0.01"), verdict="redo", reviewed_model_name="qwen3.5:9b", duration_ms=800)
    CallLog.objects.create(mission=mission, role="exec", model=baskets["cloud"], model_name="deepseek/deepseek-v4.1-flash",
                           basket="cloud", prompt="p", ok=False, error="HTTP 500")
    return mission


def test_calls_list_filters_and_preview(api, journal):
    data = api.get("/api/calls/", {"mission": journal.pk}).json()
    assert data["count"] == 3 and "prompt" not in data["results"][0]
    assert len(data["results"][-1]["prompt_preview"]) == 160
    assert api.get("/api/calls/", {"basket": "claude"}).json()["count"] == 1
    assert api.get("/api/calls/", {"ok": "false"}).json()["results"][0]["error"] == "HTTP 500"
    assert api.get("/api/calls/", {"q": "deepseek"}).json()["count"] == 1
    assert api.get("/api/calls/", {"q": "Résume"}).json()["count"] == 1


def test_call_detail_has_full_prompt(api, journal):
    cid = CallLog.objects.get(role="exec", basket="local").pk
    assert api.get(f"/api/calls/{cid}/").json()["prompt"].count("Résume") == 20


def test_export_csv_and_jsonl(api, journal):
    r = api.get("/api/calls/export/", {"fmt": "csv", "mission": journal.pk})
    body = b"".join(r.streaming_content).decode("utf-8")
    assert r["Content-Disposition"].endswith('.csv"') and body.startswith("﻿id,created_at")
    assert body.count("\n") == 4
    r = api.get("/api/calls/export/", {"fmt": "jsonl", "basket": "claude"})
    lines = b"".join(r.streaming_content).decode().strip().splitlines()
    assert json.loads(lines[0])["verdict"] == "redo"
    assert api.get("/api/calls/export/", {"fmt": "xml"}).status_code == 400


# --- Statistiques -------------------------------------------------------

def test_stats_redo_rate_and_errors(api, journal):
    data = api.get("/api/stats/").json()
    w = data["24h"]
    assert w["calls"] == 3 and w["total_cost_usd"] == "0.010000"
    qwen = next(m for m in w["by_model"] if m["model"] == "qwen3.5:9b")
    assert qwen["reviews"] == 1 and qwen["redo_rate"] == 1.0 and qwen["avg_ms"] == 1200
    deepseek = next(m for m in w["by_model"] if m["basket"] == "cloud")
    assert deepseek["error_rate"] == 1.0 and deepseek["redo_rate"] is None
    assert w["by_role"]["review"]["calls"] == 1
    assert data["30d"]["calls"] == 3


def test_stats_window_excludes_old_calls(journal):
    from datetime import timedelta

    from django.utils import timezone

    CallLog.objects.update(created_at=timezone.now() - timedelta(days=3))
    s = stats.stats()
    assert s["24h"]["calls"] == 0 and s["30d"]["calls"] == 3


def test_full_mission_journal(baskets, mission, llm):
    llm.push("claude", PLAN)
    services.plan_mission(mission)
    mission.refresh_from_db()
    llm.push("local", "v1", "v2", "résumé")
    llm.push("claude", REDO, OK, OK, "livrable")
    services.run_mission_sequential(mission)
    roles = list(CallLog.objects.order_by("id").values_list("role", flat=True))
    assert roles == ["plan", "exec", "review", "exec", "review", "exec", "review", "assemble"]
    assert mission_spent(mission) == sum(CallLog.objects.values_list("cost_usd", flat=True))


def test_num_ctx_from_routing_file_reaches_connector(db, routing_file, llm, mission):
    routing_file.write_text(routing_file.read_text() + """
baskets:
  local:
    - {name: "qwen3.5:9b", num_ctx: 65536}
    - {name: "qwen2.5-coder:14b"}
""")
    touch(routing_file)
    routing_config.read()
    big, small = AIModel.objects.get(name="qwen3.5:9b"), AIModel.objects.get(name="qwen2.5-coder:14b")
    assert (big.context_length, small.context_length) == (65536, None)
    llm.push("local", "a", "b")
    logged_call(mission_id=mission.pk, role="exec", model=big, system="", prompt="p")
    logged_call(mission_id=mission.pk, role="exec", model=small, system="", prompt="p")
    assert [c["num_ctx"] for c in llm.calls] == [65536, None]


def test_num_ctx_validated_and_exported(api, baskets, routing_file):
    assert api.patch(f"/api/models/{baskets['local'].pk}/", {"context_length": 100}, format="json").status_code == 400
    assert api.patch(f"/api/models/{baskets['local'].pk}/", {"context_length": 32768}, format="json").status_code == 200
    data = yaml.safe_load(routing_file.read_text())
    assert data["baskets"]["local"][0]["num_ctx"] == 32768
    assert "num_ctx" not in data["baskets"]["cloud"][0]


def test_written_file_is_readable_and_round_trips(db, routing_file):
    routing_file.write_text(routing_file.read_text() + BASKETS_YAML)
    before = routing_config.read()
    routing_config.save(rules={"tests": "local", "a:b": "cloud"})
    text = routing_file.read_text()
    assert "\n  tests: local\n" in text and "..." not in text  # une règle par ligne, pas de marqueur YAML parasite
    assert "    - {name: 'qwen3.5:9b'" in text  # un modèle par ligne, nom en premier
    routing_config.reset_cache()
    after = routing_config.read()
    non_empty = lambda b: {k: v for k, v in b.items() if v}  # noqa: E731 — l'export écrit aussi les paniers vides
    assert after["rules"] == {"tests": "local", "a:b": "cloud"} and non_empty(after["baskets"]) == before["baskets"]
    routing_config.save(rules={})
    routing_config.reset_cache()
    assert routing_config.read()["rules"] == {}


def test_ui_edit_survives_fresh_process(api, db, routing_file):
    """Régression : après un redémarrage, l'export ne doit pas resynchroniser la base depuis l'ancien fichier."""
    routing_file.write_text(routing_file.read_text() + BASKETS_YAML)
    routing_config.read()
    model = AIModel.objects.get(name="qwen3.5:9b")
    routing_config.reset_cache()  # nouveau processus : le fichier n'a pas encore été lu
    r = api.patch(f"/api/models/{model.pk}/", {"context_length": 12288}, format="json")
    assert r.json()["context_length"] == 12288
    model.refresh_from_db()
    assert model.context_length == 12288
    assert yaml.safe_load(routing_file.read_text())["baskets"]["local"][0]["num_ctx"] == 12288
