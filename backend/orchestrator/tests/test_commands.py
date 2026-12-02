from io import StringIO

import pytest
from django.core.management import CommandError, call_command

from orchestrator.models import AIModel, Mission, MissionStatus

from .test_services import OK, PLAN


def test_seed_models_syncs_from_routing_file(db, routing_file):
    routing_file.write_text(
        routing_file.read_text()
        + "baskets:\n  claude: [{name: claude-opus-5-5, cost_in: 4, cost_out: 20}]\n"
        + "  local: [{name: 'qwen3.5:9b'}]\n"
    )
    call_command("seed_models", stdout=StringIO())
    assert set(AIModel.objects.values_list("name", flat=True)) == {"claude-opus-5-5", "qwen3.5:9b"}


def test_seed_models_writes_db_baskets_when_section_missing(baskets, routing_file):
    import yaml

    call_command("seed_models", stdout=StringIO())
    data = yaml.safe_load(routing_file.read_text())
    assert [m["name"] for m in data["baskets"]["local"]] == ["qwen3.5:9b"]


def test_repository_routing_file_is_valid():
    from pathlib import Path

    import yaml

    from orchestrator.routing_config import validate

    cfg = validate(yaml.safe_load((Path(__file__).resolve().parents[2] / "config" / "routing.yaml").read_text()))
    assert cfg["baskets"]["claude"][0]["name"] == "claude-opus-5-5"
    assert cfg["fallback"] == ["tool", "local", "cloud", "claude"]
    comfy = [m for m in cfg["baskets"]["local"] if m["name"].startswith("comfy:")]
    workflows = Path(__file__).resolve().parents[2] / "config" / "workflows"
    assert {m["name"] for m in comfy} == {"comfy:z-image-turbo", "comfy:wan22-video", "comfy:ace-step-music"}
    for m in comfy:  # chaque modèle ComfyUI a son workflow, avec les marqueurs attendus
        text = (workflows / f"{m['name'].split(':', 1)[1]}.json").read_text()
        assert "{{prompt}}" in text and "{{seed}}" in text


def test_run_mission_cli(baskets, llm):
    llm.push("claude", PLAN, OK, OK, "livrable")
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
