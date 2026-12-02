import pytest
from rest_framework.test import APIClient

from orchestrator import tasks
from orchestrator.models import Mission, MissionStatus, SubTaskStatus

from .test_services import OK, PLAN


@pytest.fixture
def api():
    return APIClient()


@pytest.mark.django_db(transaction=True)
def test_create_mission_plans_it(api, baskets, llm):
    llm.push("claude", PLAN)
    r = api.post("/api/missions/", {"prompt": "Mission test", "budget_usd": "2.5"}, format="json")
    assert r.status_code == 201
    m = Mission.objects.get(pk=r.data["id"])
    assert m.status == MissionStatus.PLANNED and m.subtasks.count() == 2
    detail = api.get(f"/api/missions/{m.pk}/").data
    assert detail["status"] == "planned" and len(detail["subtasks"]) == 2 and detail["spent_usd"] != "0"


def test_status_and_plan_read_only(api, db):
    r = api.post("/api/missions/", {"prompt": "x", "status": "done", "plan": [1]}, format="json")
    # La planification part en tâche après commit (non exécutée dans ce test non transactionnel).
    assert r.status_code == 201 and r.data["status"] == "draft" and r.data["plan"] is None


def test_budget_must_be_positive(api, db):
    assert api.post("/api/missions/", {"prompt": "x", "budget_usd": "0"}, format="json").status_code == 400


@pytest.mark.django_db(transaction=True)
def test_run_executes_and_reviews(api, baskets, llm):
    llm.push("claude", PLAN)
    mid = api.post("/api/missions/", {"prompt": "Mission"}, format="json").data["id"]
    llm.push("local", "tests écrits", "résumé")
    llm.push("claude", OK, OK, "livrable final")
    r = api.post(f"/api/missions/{mid}/run/")
    assert r.status_code == 200 and r.data["dispatched"] == 1  # t2 dépend de t1 : lancée après
    m = Mission.objects.get(pk=mid)
    assert m.status == MissionStatus.DONE and m.result == "livrable final"
    assert set(m.subtasks.values_list("status", flat=True)) == {SubTaskStatus.DONE}


def test_run_requires_planned(api, mission):
    assert api.post(f"/api/missions/{mission.pk}/run/").status_code == 409


def test_patch_subtask_force_model(api, baskets, mission, make_subtask):
    mission.status = MissionStatus.PLANNED
    mission.save()
    st = make_subtask()
    r = api.patch(f"/api/subtasks/{st.pk}/", {"model": baskets["cloud"].pk, "instruction": "Nouvelle consigne"}, format="json")
    assert r.status_code == 200 and r.data["basket"] == "cloud" and r.data["instruction"] == "Nouvelle consigne"


def test_patch_sensitive_to_cloud_refused(api, baskets, mission, make_subtask):
    mission.status = MissionStatus.PLANNED
    mission.save()
    st = make_subtask(sensitive=True)
    r = api.patch(f"/api/subtasks/{st.pk}/", {"model": baskets["cloud"].pk}, format="json")
    assert r.status_code == 400
    st2 = make_subtask(model=baskets["cloud"])
    assert api.patch(f"/api/subtasks/{st2.pk}/", {"sensitive": True}, format="json").status_code == 400


def test_patch_refused_once_running(api, baskets, mission, make_subtask):
    mission.status = MissionStatus.RUNNING
    mission.save()
    st = make_subtask()
    assert api.patch(f"/api/subtasks/{st.pk}/", {"instruction": "x"}, format="json").status_code == 400


def test_models_crud(api, db):
    r = api.post("/api/models/", {"name": "gemma4:12b", "basket": "local"}, format="json")
    assert r.status_code == 201
    assert api.patch(f"/api/models/{r.data['id']}/", {"active": False}, format="json").data["active"] is False
    assert api.post("/api/models/", {"name": "x", "basket": "gpu"}, format="json").status_code == 400


def test_dispatch_queue(baskets, make_subtask, mocker):
    spy = mocker.patch.object(tasks.run_subtask, "apply_async")
    tasks.dispatch(make_subtask(kind="tests"))
    tasks.dispatch(make_subtask(kind="frontend"))
    tasks.dispatch(make_subtask(kind="frontend", sensitive=True))
    queues = [c.kwargs["queue"] for c in spy.call_args_list]
    assert queues == ["gpu", "celery", "gpu"]


def test_unexpected_error_marks_subtask_failed(baskets, mission, make_subtask, mocker):
    mission.status = MissionStatus.RUNNING
    mission.save()
    st = make_subtask()
    mocker.patch("orchestrator.services.execute_subtask", side_effect=RuntimeError("bug"))
    with pytest.raises(RuntimeError):
        tasks.run_subtask(st.pk)
    st.refresh_from_db()
    mission.refresh_from_db()
    assert st.status == SubTaskStatus.FAILED and "RuntimeError" in st.error
    assert mission.status == MissionStatus.FAILED


def test_redelivered_task_resumes_running_subtask(baskets, mission, make_subtask, llm, mocker):
    st = make_subtask(status=SubTaskStatus.RUNNING)
    llm.push("local", "repris")
    mocker.patch.object(tasks.review_subtask, "apply_async")
    tasks.run_subtask.push_request(delivery_info={"redelivered": True})
    try:
        tasks.run_subtask.run(st.pk)
    finally:
        tasks.run_subtask.pop_request()
    st.refresh_from_db()
    assert st.status == SubTaskStatus.TO_REVIEW


def test_fresh_delivery_does_not_resume_running_subtask(baskets, mission, make_subtask, llm):
    st = make_subtask(status=SubTaskStatus.RUNNING)
    tasks.run_subtask.push_request(delivery_info={"redelivered": False})
    try:
        tasks.run_subtask.run(st.pk)
    finally:
        tasks.run_subtask.pop_request()
    assert llm.calls == []
