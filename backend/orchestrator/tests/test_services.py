from decimal import Decimal

import pytest

from orchestrator import services
from orchestrator.models import MissionStatus, SubTaskStatus

PLAN = {
    "subtasks": [
        {"ref": "t1", "kind": "tests", "instruction": "Écris les tests", "acceptance": "pytest passe", "sensitive": False, "depends_on": []},
        {"ref": "t2", "kind": "summary", "instruction": "Résume les logs clients", "acceptance": "", "sensitive": True, "depends_on": ["t1"]},
    ]
}
OK = {"verdict": "ok", "feedback": "", "final": ""}
REDO = {"verdict": "redo", "feedback": "Ajoute un cas vide", "final": ""}


# --- Planification ------------------------------------------------------

def test_plan_creates_subtasks_and_counts_claude_cost(baskets, mission, llm):
    llm.push("claude", PLAN)
    services.plan_mission(mission)
    mission.refresh_from_db()
    assert mission.status == MissionStatus.PLANNED
    assert [s.ref for s in mission.subtasks.all()] == ["t1", "t2"]
    assert mission.subtasks.get(ref="t2").sensitive is True
    # 1000 jetons x 4 $/M + 500 x 20 $/M
    assert mission.claude_cost == Decimal("0.014")
    assert llm.calls[0]["schema"] is not None


def test_replan_replaces_subtasks(baskets, mission, llm):
    llm.push("claude", PLAN, {"subtasks": [PLAN["subtasks"][0]]})
    services.plan_mission(mission)
    services.plan_mission(mission)
    assert mission.subtasks.count() == 1


def test_plan_invalid_json_fails_mission(baskets, mission, llm):
    llm.push("claude", "désolé, pas de plan")
    services.plan_mission(mission)
    mission.refresh_from_db()
    assert mission.status == MissionStatus.FAILED and "Plan invalide" in mission.error


def test_plan_connector_error_fails_mission(baskets, mission, llm, down):
    llm.push("claude", down)
    services.plan_mission(mission)
    mission.refresh_from_db()
    assert mission.status == MissionStatus.FAILED and "injoignable" in mission.error


# --- Exécution et repli -------------------------------------------------

def test_execute_local_success(baskets, make_subtask, llm):
    llm.push("local", "def test_x(): pass")
    st = services.execute_subtask(make_subtask(kind="tests"))
    assert st.status == SubTaskStatus.TO_REVIEW
    assert st.model == baskets["local"] and st.cost_usd == 0 and st.tokens_in == 1000


def test_execute_falls_back_local_to_cloud(baskets, make_subtask, llm, down):
    llm.push("local", down).push("cloud", "résultat cloud")
    st = services.execute_subtask(make_subtask(kind="tests"))
    assert llm.baskets_called() == ["local", "cloud"]
    assert st.model == baskets["cloud"] and st.status == SubTaskStatus.TO_REVIEW
    assert st.cost_usd == Decimal("0.002")  # 1000 x 1 $/M + 500 x 2 $/M


def test_sensitive_falls_back_to_claude_never_cloud(baskets, make_subtask, llm, down):
    llm.push("local", down).push("claude", "fait par Claude")
    st = services.execute_subtask(make_subtask(kind="tests", sensitive=True))
    assert llm.baskets_called() == ["local", "claude"]
    # Fait par Claude : validé directement, pas de relecture.
    assert st.status == SubTaskStatus.DONE and st.model == baskets["claude"]


def test_all_baskets_down(baskets, make_subtask, llm, down):
    llm.push("local", down).push("cloud", down).push("claude", down)
    st = services.execute_subtask(make_subtask(kind="tests"))
    assert st.status == SubTaskStatus.FAILED and st.error.count("injoignable") == 3


def test_no_double_execution(baskets, make_subtask, llm):
    st = make_subtask(status=SubTaskStatus.RUNNING)
    services.execute_subtask(st)
    assert llm.calls == []


def test_resume_running_subtask_after_worker_crash(baskets, make_subtask, llm):
    llm.push("local", "repris")
    st = services.execute_subtask(make_subtask(status=SubTaskStatus.RUNNING), resume=True)
    assert st.status == SubTaskStatus.TO_REVIEW and st.result == "repris"


def test_resume_does_not_rerun_finished_subtask(baskets, make_subtask, llm):
    services.execute_subtask(make_subtask(status=SubTaskStatus.DONE), resume=True)
    assert llm.calls == []


# --- Relecture ----------------------------------------------------------

def test_review_ok(baskets, make_subtask, llm):
    st = make_subtask(status=SubTaskStatus.TO_REVIEW, model=baskets["local"], result="r")
    llm.push("claude", OK)
    assert services.review_subtask(st) == services.OK
    st.refresh_from_db()
    assert st.status == SubTaskStatus.DONE
    st.mission.refresh_from_db()
    assert st.mission.claude_cost > 0


def test_review_redo_then_feedback_in_next_prompt(baskets, make_subtask, llm):
    st = make_subtask(status=SubTaskStatus.TO_REVIEW, model=baskets["local"], result="v1")
    llm.push("claude", REDO)
    assert services.review_subtask(st) == services.REDO
    st.refresh_from_db()
    assert st.status == SubTaskStatus.PENDING and st.attempts == 1
    llm.push("local", "v2")
    services.execute_subtask(st)
    prompt = llm.calls[-1]["prompt"]
    assert "Ajoute un cas vide" in prompt and "v1" in prompt


def test_review_takeover_with_final(baskets, make_subtask, llm):
    st = make_subtask(status=SubTaskStatus.TO_REVIEW, model=baskets["local"], result="mauvais")
    llm.push("claude", {"verdict": "takeover", "feedback": "hors sujet", "final": "bon résultat"})
    assert services.review_subtask(st) == services.TAKEOVER
    st.refresh_from_db()
    assert (st.status, st.result, st.model) == (SubTaskStatus.DONE, "bon résultat", baskets["claude"])


def test_redo_capped_then_claude_takes_over(baskets, make_subtask, llm):
    st = make_subtask(status=SubTaskStatus.TO_REVIEW, model=baskets["local"], result="v3", attempts=2)
    llm.push("claude", REDO, "version de Claude")
    assert services.review_subtask(st) == services.TAKEOVER
    st.refresh_from_db()
    assert st.status == SubTaskStatus.DONE and st.result == "version de Claude" and st.attempts == 2
    assert "Ajoute un cas vide" in llm.calls[-1]["prompt"]


def test_review_failure_marks_failed(baskets, make_subtask, llm, down):
    st = make_subtask(status=SubTaskStatus.TO_REVIEW, model=baskets["local"], result="r")
    llm.push("claude", down)
    assert services.review_subtask(st) is None
    st.refresh_from_db()
    assert st.status == SubTaskStatus.FAILED


# --- Mission complète (séquentielle) -------------------------------------

def test_run_mission_sequential(baskets, mission, llm):
    llm.push("claude", PLAN)
    services.plan_mission(mission)
    mission.refresh_from_db()
    # t1 : local -> redo -> local -> ok ; t2 (sensible) : local -> ok
    llm.push("local", "v1", "v2", "résumé")
    llm.push("claude", REDO, OK, OK, "livrable final")
    services.run_mission_sequential(mission)
    assert mission.status == MissionStatus.DONE
    assert mission.result == "livrable final"
    assert llm.calls[-1]["system"].startswith("Tu es l'orchestrateur. Toutes les sous-tâches")
    assert "cloud" not in llm.baskets_called()
    t1 = mission.subtasks.get(ref="t1")
    assert t1.result == "v2" and t1.attempts == 1


def test_start_requires_planned(mission):
    with pytest.raises(ValueError):
        services.start_mission(mission)


def test_finish_marks_failed_when_a_subtask_failed(baskets, mission, make_subtask):
    mission.status = MissionStatus.RUNNING
    mission.save()
    make_subtask(status=SubTaskStatus.DONE)
    make_subtask(status=SubTaskStatus.FAILED)
    assert services.finish_mission_if_complete(mission.pk)
    mission.refresh_from_db()
    assert mission.status == MissionStatus.FAILED
