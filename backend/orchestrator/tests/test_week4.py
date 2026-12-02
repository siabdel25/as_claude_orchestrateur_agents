"""Semaine 4 : bibliothèque d'agents, exécution parallèle avec dépendances, assemblage, ComfyUI, fichiers de mission."""
import json
from decimal import Decimal
from io import StringIO
from pathlib import Path

import httpx
import pytest
from django.conf import settings as dj_settings
from django.core.management import CommandError, call_command
from rest_framework.test import APIClient

from orchestrator import agents, artifacts, prompts, router, services, tasks
from orchestrator.connectors import ConnectorError, comfy, gpu
from orchestrator.models import Agent, AIModel, CallLog, Mission, MissionStatus, SubTaskStatus
from orchestrator.planning import PlanError, parse_plan

from .test_services import OK

REPO_AGENTS = Path(__file__).resolve().parents[2] / "config" / "agents"


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def running(mission):
    mission.status = MissionStatus.RUNNING
    mission.save()
    return mission


# --- Fichiers d'agents --------------------------------------------------

AGENT_MD = """---
name: Test Writer
description: Écrit des tests
model: qwen3.5:9b
kinds: [Tests, review]
tools: Read, Grep
---

Tu écris des tests.
"""


def test_parse_agent_file():
    d = agents.parse_agent_file(AGENT_MD, "x.md")
    assert d == {"slug": "test-writer", "description": "Écrit des tests", "system_prompt": "Tu écris des tests.",
                 "kinds": ["review", "tests"], "model": "qwen3.5:9b"}
    assert agents.parse_agent_file("---\ndescription: d\nkinds: a, b\n---\nCorps", "mon-agent.md")["kinds"] == ["a", "b"]


@pytest.mark.parametrize("text, message", [
    ("pas d'en-tête", "en-tête"),
    ("---\nname: x\n---\n", "vide"),
    ("---\n[1, 2]\n---\ncorps", "dictionnaire"),
    ("---\nname: x\nkinds: {a: 1}\n---\ncorps", "liste"),
    ("---\nname: : :\n---\ncorps", "YAML"),
])
def test_parse_agent_file_errors(text, message):
    with pytest.raises(agents.AgentFileError, match=message):
        agents.parse_agent_file(text, "x.md")


def test_import_repository_agents(baskets):
    AIModel.objects.create(name="qwen2.5-coder:14b", basket="local")
    AIModel.objects.create(name="comfy:z-image-turbo", basket="local")
    out = StringIO()
    call_command("import_agents", str(REPO_AGENTS), stdout=out)
    n = len(list(REPO_AGENTS.glob("*.md")))
    assert n >= 10 and Agent.objects.count() == n
    img = Agent.objects.get(slug="image-maker")
    assert img.kinds == ["image"] and img.default_model.name == "comfy:z-image-turbo"
    tw = Agent.objects.get(slug="test-writer")
    assert tw.kinds == ["tests"] and tw.default_model.name == "qwen2.5-coder:14b"
    assert Agent.objects.get(slug="frontend-dev").default_model is None
    assert f"{n} créé(s)" in out.getvalue()
    assert Agent.objects.get(slug="music-maker").kinds == ["audio", "music"]
    call_command("import_agents", str(REPO_AGENTS), stdout=StringIO())  # idempotent
    assert Agent.objects.count() == n


def test_import_if_empty_preserves_ui_edits(baskets):
    call_command("import_agents", str(REPO_AGENTS), "--if-empty", stdout=StringIO())
    Agent.objects.filter(slug="summarizer").update(system_prompt="modifié dans l'interface")
    out = StringIO()
    call_command("import_agents", str(REPO_AGENTS), "--if-empty", stdout=out)
    assert "import ignoré" in out.getvalue()
    assert Agent.objects.get(slug="summarizer").system_prompt == "modifié dans l'interface"


def test_import_dry_run_warnings_and_errors(db, tmp_path):
    (tmp_path / "a.md").write_text("---\nname: a\nmodel: sonnet\n---\nPrompt")
    (tmp_path / "b.md").write_text("cassé")
    out, err = StringIO(), StringIO()
    call_command("import_agents", str(tmp_path), "--dry-run", stdout=out, stderr=err)
    assert Agent.objects.count() == 0
    assert "aucun type" in out.getvalue() and "[simulation] 1 créé(s)" in out.getvalue()
    assert "Ignoré" in err.getvalue()
    with pytest.raises(CommandError):
        call_command("import_agents", str(tmp_path / "absent"), stdout=StringIO())


def test_export_round_trip(baskets, tmp_path):
    Agent.objects.create(slug="sum", description="Résume", system_prompt="Résume bien.", kinds=["summary"],
                         default_model=baskets["local"])
    call_command("export_agents", str(tmp_path), stdout=StringIO())
    data = agents.parse_agent_file((tmp_path / "sum.md").read_text(), "sum.md")
    assert data == {"slug": "sum", "description": "Résume", "system_prompt": "Résume bien.", "kinds": ["summary"],
                    "model": "qwen3.5:9b"}


# --- Agents dans le plan et l'exécution ---------------------------------

@pytest.fixture
def tester(baskets):
    return Agent.objects.create(slug="test-writer", description="Écrit des tests", system_prompt="PROMPT AGENT",
                                kinds=["tests"], default_model=baskets["cloud"])


def test_for_kind_and_catalog(tester):
    Agent.objects.create(slug="inactif", system_prompt="x", kinds=["tests"], active=False)
    assert agents.for_kind("tests") == tester and agents.for_kind("poetry") is None
    assert "test-writer (types : tests)" in agents.catalog()


def test_plan_gives_planner_the_catalog_and_assigns_agents(tester, mission, llm):
    from .test_services import PLAN

    llm.push("claude", PLAN)
    services.plan_mission(mission)
    system = llm.calls[0]["system"]
    assert "Agents spécialisés disponibles" in system and "test-writer" in system and "image" in system
    assert mission.subtasks.get(ref="t1").agent == tester
    assert mission.subtasks.get(ref="t2").agent is None


def test_execution_uses_agent_prompt_and_preferred_model(tester, make_subtask, llm):
    llm.push("cloud", "tests écrits")
    st = services.execute_subtask(make_subtask(kind="tests", agent=tester))
    assert llm.calls[0]["system"] == "PROMPT AGENT" and llm.calls[0]["basket"] == "cloud"
    assert st.model == tester.default_model


def test_agent_cloud_model_skipped_for_sensitive(tester, make_subtask):
    st = make_subtask(kind="tests", agent=tester, sensitive=True)
    assert [m.basket for m in router.candidates(st)] == ["local", "claude"]


def test_forced_model_beats_agent_model(tester, baskets, make_subtask):
    st = make_subtask(kind="tests", agent=tester, model=baskets["local"])
    assert [m.basket for m in router.candidates(st)][:2] == ["local", "cloud"]


def test_agents_api(api, baskets):
    r = api.post("/api/agents/", {"slug": "doc", "system_prompt": "Écris.", "kinds": ["Docs", " docs "]}, format="json")
    assert r.status_code == 201 and r.json()["kinds"] == ["docs"]
    assert api.post("/api/agents/", {"slug": "x", "system_prompt": "p", "kinds": ["a b"]}, format="json").status_code == 400
    comfy_model = AIModel.objects.create(name="comfy:z-image", basket="local")
    bad = {"slug": "y", "system_prompt": "p", "kinds": ["summary"], "default_model": comfy_model.pk}
    assert api.post("/api/agents/", bad, format="json").status_code == 400
    mixed = {"slug": "z", "system_prompt": "p", "kinds": ["image", "summary"], "default_model": comfy_model.pk}
    assert api.post("/api/agents/", mixed, format="json").status_code == 400
    ok = {"slug": "img", "system_prompt": "p", "kinds": ["image"], "default_model": comfy_model.pk}
    assert api.post("/api/agents/", ok, format="json").json()["default_model_name"] == "comfy:z-image"


def test_plan_agent_editable_before_run(api, tester, mission, make_subtask):
    mission.status = MissionStatus.PLANNED
    mission.save()
    st = make_subtask(kind="tests")
    r = api.patch(f"/api/subtasks/{st.pk}/", {"agent": tester.pk}, format="json")
    assert r.status_code == 200 and r.json()["agent_slug"] == "test-writer"


# --- Dépendances et parallélisme ----------------------------------------

def test_cycle_rejected():
    text = json.dumps([
        {"ref": "a", "kind": "x", "instruction": "i", "depends_on": ["c"]},
        {"ref": "b", "kind": "x", "instruction": "i", "depends_on": ["a"]},
        {"ref": "c", "kind": "x", "instruction": "i", "depends_on": ["b"]},
    ])
    with pytest.raises(PlanError, match="circulaires"):
        parse_plan(text)


def test_ready_subtasks_and_dependency_results_in_prompt(baskets, running, make_subtask, llm):
    a = make_subtask(ref="a", status=SubTaskStatus.DONE, result="RÉSULTAT A")
    b = make_subtask(ref="b", depends_on=["a"])
    c = make_subtask(ref="c", depends_on=["a", "b"])
    assert [s.ref for s in services.ready_subtasks(running.pk)] == ["b"]
    llm.push("local", "ok")
    services.execute_subtask(b)
    assert "Résultats des étapes précédentes" in llm.calls[0]["prompt"] and "RÉSULTAT A" in llm.calls[0]["prompt"]
    assert c.status == SubTaskStatus.PENDING and a.result


def test_dependency_result_clipped(baskets, make_subtask, settings):
    a = make_subtask(ref="a", status=SubTaskStatus.DONE, result="x" * 50)
    b = make_subtask(ref="b", depends_on=["a"])
    text = prompts.execution_prompt(b, services.dependencies_of(b), 10)
    assert "40 caractères coupés" in text and a


def test_independent_subtasks_dispatched_together(baskets, running, make_subtask, mocker):
    spy = mocker.patch.object(tasks.run_subtask, "apply_async")
    make_subtask(ref="a", kind="tests")
    make_subtask(ref="b", kind="frontend")
    make_subtask(ref="c", depends_on=["a", "b"])
    launched = tasks.advance(running.pk)
    assert [s.ref for s in launched] == ["a", "b"]
    assert [c.kwargs["queue"] for c in spy.call_args_list] == ["gpu", "celery"]
    assert tasks.advance(running.pk) == []  # rien de nouveau : a et b déjà en file, c attend


def test_dispatch_is_claimed_once(baskets, make_subtask, mocker):
    spy = mocker.patch.object(tasks.run_subtask, "apply_async")
    st = make_subtask()
    assert tasks.dispatch(st) is True and tasks.dispatch(st) is False
    assert spy.call_count == 1


@pytest.mark.django_db(transaction=True)
def test_dependency_chain_runs_in_order_and_assembles(api, baskets, llm):
    m = Mission.objects.create(prompt="Écris puis teste", status=MissionStatus.PLANNED)
    m.subtasks.create(ref="code", kind="code", instruction="Écris", position=0)
    m.subtasks.create(ref="tests", kind="tests", instruction="Teste", position=1, depends_on=["code"])
    llm.push("local", "def f(): pass", "def test_f(): ...")
    llm.push("claude", OK, OK, "LIVRABLE")
    assert api.post(f"/api/missions/{m.pk}/run/").json()["dispatched"] == 1
    m.refresh_from_db()
    assert m.status == MissionStatus.DONE and m.result == "LIVRABLE"
    exec_prompts = [c["prompt"] for c in llm.calls if c["basket"] == "local"]
    assert "def f(): pass" in exec_prompts[1]  # le résultat de « code » est transmis à « tests »
    assert CallLog.objects.filter(role="assemble").count() == 1
    m.refresh_from_db()
    assert m.claude_cost > 0


@pytest.mark.django_db(transaction=True)
def test_failed_dependency_stalls_then_retry_resumes(api, baskets, llm, down):
    m = Mission.objects.create(prompt="m", status=MissionStatus.PLANNED)
    a = m.subtasks.create(ref="a", kind="tests", instruction="i", position=0)
    m.subtasks.create(ref="b", kind="tests", instruction="j", position=1, depends_on=["a"])
    llm.push("local", down).push("cloud", down).push("claude", down)
    api.post(f"/api/missions/{m.pk}/run/")
    m.refresh_from_db()
    assert m.status == MissionStatus.FAILED and "dépendances en échec : a" in m.error
    assert m.subtasks.get(ref="b").status == SubTaskStatus.PENDING

    llm.push("local", "ok a", "ok b")
    llm.push("claude", OK, OK, "final")
    assert api.post(f"/api/subtasks/{a.pk}/retry/").json() == {"stage": "execute"}
    m.refresh_from_db()
    assert m.status == MissionStatus.DONE and m.result == "final" and m.error == ""


# --- Assemblage ---------------------------------------------------------

def test_single_subtask_needs_no_assembly(baskets, running, make_subtask, llm):
    make_subtask(status=SubTaskStatus.DONE, result="unique")
    assert services.finish_mission_if_complete(running.pk) == "done"
    running.refresh_from_db()
    assert running.result == "unique" and llm.calls == []


def test_assembly_without_budget_concatenates(baskets, running, make_subtask, llm):
    make_subtask(ref="a", status=SubTaskStatus.DONE, result="AAA")
    make_subtask(ref="b", status=SubTaskStatus.DONE, result="BBB")
    CallLog.objects.create(mission=running, role="plan", model_name="x", basket="claude", prompt="p", cost_usd=Decimal("5"))
    assert services.finish_mission_if_complete(running.pk) == "assemble"
    m = services.assemble_mission(running.pk)
    assert m.status == MissionStatus.DONE and "AAA" in m.result and "BBB" in m.result and "Budget" in m.error
    assert llm.calls == []
    assert services.assemble_mission(running.pk) is None  # déjà assemblée : rien à refaire


def test_assembly_failure_falls_back(baskets, running, make_subtask, llm, down):
    make_subtask(ref="a", status=SubTaskStatus.DONE, result="AAA")
    make_subtask(ref="b", status=SubTaskStatus.DONE, result="BBB")
    llm.push("claude", down)
    m = services.assemble_mission(running.pk)
    assert m.status == MissionStatus.DONE and "## a" in m.result and "Assemblage par Claude impossible" in m.error


# --- Types média et ComfyUI ----------------------------------------------

@pytest.fixture
def comfy_model(db):
    return AIModel.objects.create(name="comfy:z-image", basket="local", priority=50)


def test_media_kinds_only_go_to_comfy(baskets, comfy_model, make_subtask):
    assert router.candidates(make_subtask(kind="image")) == [comfy_model]
    assert comfy_model not in router.candidates(make_subtask(kind="summary"))
    assert router.candidates(make_subtask(kind="summary"))[0] == baskets["local"]


def test_forced_model_must_match_media(api, baskets, comfy_model, mission, make_subtask):
    mission.status = MissionStatus.PLANNED
    mission.save()
    st = make_subtask(kind="summary")
    assert api.patch(f"/api/subtasks/{st.pk}/", {"model": comfy_model.pk}, format="json").status_code == 400
    img = make_subtask(kind="image")
    assert api.patch(f"/api/subtasks/{img.pk}/", {"model": comfy_model.pk}, format="json").status_code == 200


def test_comfy_result_skips_text_review(baskets, comfy_model, make_subtask, llm):
    llm.push("local", "Fichiers produits :\n- work/image.png")
    st = services.execute_subtask(make_subtask(kind="image"))
    assert st.status == SubTaskStatus.DONE and st.model == comfy_model
    assert llm.calls[0]["workdir"] == artifacts.area(st.mission_id, "work") / st.ref


def write_workflow(name="z-image", content=None):
    d = Path(dj_settings.WORKFLOWS_DIR)
    d.mkdir(parents=True, exist_ok=True)
    wf = content or {"3": {"inputs": {"seed": "{{seed}}"}}, "6": {"inputs": {"text": "Photo : {{prompt}}"}}}
    (d / f"{name}.json").write_text(json.dumps(wf))


class FakeComfy:
    def __init__(self, status="success", outputs=None, pending_rounds=1):
        self.posted, self.pending, self.status, self.messages = None, pending_rounds, status, []
        self.outputs = outputs if outputs is not None else {
            "9": {"images": [{"filename": "out.png", "subfolder": "", "type": "output"},
                             {"filename": "preview.png", "subfolder": "", "type": "temp"}]}
        }

    def post(self, url, json=None, timeout=None):
        req = httpx.Request("POST", url)
        if url.endswith("/prompt"):
            self.posted = json
            return httpx.Response(200, json={"prompt_id": "p1"}, request=req)
        return httpx.Response(200, json={}, request=req)

    def get(self, url, params=None, timeout=None):
        req = httpx.Request("GET", url)
        if "/history/" in url:
            if self.pending:
                self.pending -= 1
                return httpx.Response(200, json={}, request=req)
            return httpx.Response(200, json={"p1": {"status": {"status_str": self.status, "messages": self.messages},
                                                     "outputs": self.outputs}}, request=req)
        if url.endswith("/view"):
            return httpx.Response(200, content=b"PNGDATA", request=req)
        return httpx.Response(404, request=req)


@pytest.fixture
def fake_comfy(mocker, settings):
    settings.COMFY_URL = "http://comfyui:8188"
    fake = FakeComfy()
    mocker.patch("orchestrator.connectors.comfy.httpx.post", side_effect=fake.post)
    mocker.patch("orchestrator.connectors.comfy.httpx.get", side_effect=fake.get)
    return fake


def test_comfy_full_job(fake_comfy, tmp_path):
    write_workflow()
    work = tmp_path / "m" / "work"
    (work).mkdir(parents=True)
    (work / "out.png").write_bytes(b"ancien")  # jamais écrasé
    res = comfy.call_comfy("comfy:z-image", "un vase bleu", workdir=work, poll=0)
    wf = fake_comfy.posted["prompt"]
    assert wf["6"]["inputs"]["text"] == "Photo : un vase bleu" and isinstance(wf["3"]["inputs"]["seed"], int)
    assert (work / "out-1.png").read_bytes() == b"PNGDATA" and not (work / "preview.png").exists()
    assert res.text == "Fichiers produits :\n- work/out-1.png"


def test_comfy_errors(fake_comfy, tmp_path, settings):
    with pytest.raises(ConnectorError, match="introuvable"):
        comfy.call_comfy("comfy:absent", "p", workdir=tmp_path, poll=0)
    write_workflow("sans-marqueur", {"6": {"inputs": {"text": "fixe"}}})
    with pytest.raises(ConnectorError, match="marqueur"):
        comfy.call_comfy("comfy:sans-marqueur", "p", workdir=tmp_path, poll=0)
    with pytest.raises(ConnectorError, match="invalide"):
        comfy.call_comfy("comfy:../secret", "p", workdir=tmp_path, poll=0)
    write_workflow()
    fake_comfy.status = "error"
    fake_comfy.messages = [["execution_start", {}], ["execution_error", {
        "node_type": "TextEncodeAceStepAudio1.5", "node_id": "94", "exception_type": "RuntimeError",
        "exception_message": "CUDA driver version is insufficient for CUDA runtime version\n"}]]
    with pytest.raises(ConnectorError, match=r"échec du workflow z-image\.json — TextEncodeAceStepAudio1\.5 \(nœud 94\) : "
                                             r"RuntimeError: CUDA driver version is insufficient"):
        comfy.call_comfy("comfy:z-image", "p", workdir=tmp_path, poll=0)
    fake_comfy.status, fake_comfy.outputs = "success", {}
    with pytest.raises(ConnectorError, match="aucun fichier"):
        comfy.call_comfy("comfy:z-image", "p", workdir=tmp_path, poll=0)
    settings.COMFY_TIMEOUT, fake_comfy.pending = 0, 10**6
    with pytest.raises(ConnectorError, match="délai"):
        comfy.call_comfy("comfy:z-image", "p", workdir=tmp_path, poll=0)
    settings.COMFY_URL = ""
    with pytest.raises(ConnectorError, match="désactivé"):
        comfy.call_comfy("comfy:z-image", "p", workdir=tmp_path, poll=0)


def test_gpu_switch_unloads_the_other(mocker, settings):
    settings.COMFY_URL = "http://comfyui:8188"
    unload = mocker.patch.object(gpu, "unload_ollama")
    free = mocker.patch.object(gpu, "free_comfy")
    gpu.use("ollama")
    gpu.use("ollama")
    gpu.use("comfy")
    gpu.use("comfy")
    gpu.use("ollama")
    assert free.call_count == 2 and unload.call_count == 1


def test_unload_ollama_calls_keep_alive_zero(mocker):
    get = mocker.patch("orchestrator.connectors.gpu.httpx.get", return_value=httpx.Response(
        200, json={"models": [{"name": "qwen3.5:9b"}]}, request=httpx.Request("GET", "http://x")))
    post = mocker.patch("orchestrator.connectors.gpu.httpx.post")
    assert gpu.unload_ollama() == ["qwen3.5:9b"]
    assert post.call_args.kwargs["json"] == {"model": "qwen3.5:9b", "keep_alive": 0} and get.called


def test_connector_routes_comfy_and_switches_gpu(mocker, settings):
    from orchestrator import connectors

    use = mocker.patch.object(gpu, "use")
    mocker.patch("orchestrator.connectors.call_comfy", return_value="R")
    mocker.patch("orchestrator.connectors.call_ollama", return_value="T")
    assert connectors.call("local", "comfy:z", "", "p", workdir=Path("/tmp")) == "R"
    assert connectors.call("local", "qwen3.5:9b", "", "p") == "T"
    assert [c.args[0] for c in use.call_args_list] == ["comfy", "ollama"]


def test_dashboard_comfy_state(mocker, settings):
    from orchestrator import dashboard

    assert dashboard.comfy_state() == {"status": "disabled"}
    settings.COMFY_URL = "http://comfyui:8188"
    mocker.patch("orchestrator.dashboard.httpx.get", return_value=httpx.Response(
        200, json={"devices": [{"vram_total": 12 * 2**30, "vram_free": 4 * 2**30}]}, request=httpx.Request("GET", "http://x")))
    assert dashboard.comfy_state() == {"status": "ok", "vram_total_mb": 12288, "vram_free_mb": 4096}


# --- Fichiers de mission ------------------------------------------------

@pytest.mark.parametrize("bad", ["../x", "/etc/passwd", "work/../../x", "autre/x", ""])
def test_safe_path_rejects_escapes(bad):
    with pytest.raises(artifacts.UnsafePath):
        artifacts.safe_path(1, bad)


def test_files_api(api, mission):
    work = artifacts.area(mission.pk, "work")
    (work / "image.png").write_bytes(b"PNG")
    listing = api.get(f"/api/missions/{mission.pk}/files/").json()
    assert listing[0]["path"] == "work/image.png" and listing[0]["size"] == 3
    r = api.get(f"/api/missions/{mission.pk}/files/download/", {"path": "work/image.png"})
    assert r.status_code == 200 and b"".join(r.streaming_content) == b"PNG" and "attachment" in r["Content-Disposition"]
    assert api.get(f"/api/missions/{mission.pk}/files/download/", {"path": "../secret"}).status_code == 400
    assert api.get(f"/api/missions/{mission.pk}/files/download/", {"path": "work/absent.png"}).status_code == 404
