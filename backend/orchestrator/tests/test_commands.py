from io import StringIO

import pytest
from django.core.management import CommandError, call_command

from orchestrator.models import AIModel, Mission, MissionStatus

from .test_services import OK, PLAN


def test_seed_models_idempotent(db):
    call_command("seed_models", stdout=StringIO())
    n = AIModel.objects.count()
    AIModel.objects.filter(name="qwen3.5:9b").update(priority=99)
    call_command("seed_models", stdout=StringIO())
    assert AIModel.objects.count() == n
    assert AIModel.objects.get(name="qwen3.5:9b").priority == 99
    call_command("seed_models", "--force", stdout=StringIO())
    assert AIModel.objects.get(name="qwen3.5:9b").priority == 10
    assert set(AIModel.objects.values_list("basket", flat=True)) == {"claude", "cloud", "local"}


def test_run_mission_cli(baskets, llm):
    llm.push("claude", PLAN, OK, OK)
    llm.push("local", "tests", "résumé")
    out = StringIO()
    call_command("run_mission", "Mission CLI", "--yes", stdout=out)
    m = Mission.objects.get()
    assert m.status == MissionStatus.DONE
    assert "Plan de la mission" in out.getvalue() and "done" in out.getvalue()


def test_run_mission_plan_only(baskets, llm):
    llm.push("claude", PLAN)
    call_command("run_mission", "Mission", "--plan-only", stdout=StringIO())
    assert Mission.objects.get().status == MissionStatus.PLANNED


def test_run_mission_errors(db):
    with pytest.raises(CommandError):
        call_command("run_mission", stdout=StringIO())
    with pytest.raises(CommandError):
        call_command("run_mission", "--id", "999", stdout=StringIO())
