"""Semaine 5 (P1) : domaines, outils sans IA, fichiers de mission (entrées, conversion, sorties JSON, publication)."""
import io
import json
import zipfile
from io import StringIO
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command

from orchestrator import artifacts, missionfiles, router, services, tasks, tools
from orchestrator.connectors import ConnectorError
from orchestrator.models import Agent, AIModel, CallLog, Client, Domain, DomainModel, Mission, MissionStatus, SubTaskStatus

from .pdfs import make_pdf
from .test_services import OK

REPO = Path(__file__).resolve().parents[2] / "config"
INVOICE = ["Facture FA-2026-042", "Client : Dupont SARL", "Total TTC : 1 234,56 EUR"]




@pytest.fixture
def tool_models(db):
    return {
        "pdf_text": AIModel.objects.create(name="tool:pdf_text", basket="tool", priority=10),
        "pdf_ocr": AIModel.objects.create(name="tool:pdf_ocr", basket="tool", priority=20),
    }


@pytest.fixture
def documents(baskets, tool_models):
    vision = AIModel.objects.create(name="glm-ocr:latest", basket="local", vision=True, priority=30)
    d = Domain.objects.create(slug="documents", name="Documents", cloud_allowed=False,
                              rules={"extraction": "local", "ocr": "tool"})
    for i, m in enumerate([tool_models["pdf_text"], tool_models["pdf_ocr"], vision, baskets["local"]]):
        DomainModel.objects.create(domain=d, model=m, rank=i)
    return d


def put_input(mission, name, data):
    path = artifacts.area(mission.pk, "input") / name
    path.write_bytes(data)
    return path


# --- Outils ---------------------------------------------------------------

def test_pdf_text_tool(tmp_path):
    (tmp_path / "in").mkdir()
    pdf = tmp_path / "in" / "facture.pdf"
    pdf.write_bytes(make_pdf(INVOICE))
    work = tmp_path / "m" / "work" / "t1"
    res = tools.call_tool("tool:pdf_text", files=[pdf], workdir=work)
    assert "Total TTC : 1 234,56 EUR" in (work / "facture.txt").read_text()
    assert res.text.startswith("Fichiers produits :\n- work/t1/facture.txt") and res.tokens_in == 0


def test_pdf_text_tool_scanned_and_errors(tmp_path):
    scan = tmp_path / "scan.pdf"
    scan.write_bytes(make_pdf(None))
    with pytest.raises(ConnectorError, match="OCR nécessaire"):
        tools.call_tool("tool:pdf_text", files=[scan], workdir=tmp_path / "m" / "work" / "t1")
    with pytest.raises(ConnectorError, match="Aucun fichier PDF"):
        tools.call_tool("tool:pdf_text", files=[], workdir=tmp_path / "m" / "work" / "t1")
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"pas un pdf")
    with pytest.raises(ConnectorError, match="Lecture impossible"):
        tools.call_tool("tool:pdf_text", files=[bad], workdir=tmp_path / "m" / "work" / "t1")
    with pytest.raises(ConnectorError, match="inconnu"):
        tools.call_tool("tool:absent", files=[scan], workdir=tmp_path)


def test_pdf_ocr_without_tesseract(tmp_path, mocker):
    mocker.patch("orchestrator.tools.shutil.which", return_value=None)
    scan = tmp_path / "scan.pdf"
    scan.write_bytes(make_pdf(None))
    with pytest.raises(ConnectorError, match="Tesseract"):
        tools.call_tool("tool:pdf_ocr", files=[scan], workdir=tmp_path / "m" / "work" / "t1")


# --- Routeur et domaines ------------------------------------------------

def test_tool_first_only_for_covered_kinds(baskets, tool_models, make_subtask):
    names = [m.name for m in router.candidates(make_subtask(kind="ocr"))]
    assert names[:2] == ["tool:pdf_text", "tool:pdf_ocr"] and names[2] == "qwen3.5:9b"
    assert all(not n.startswith("tool:") for n in (m.name for m in router.candidates(make_subtask(kind="summary"))))


def test_domain_rules_preferences_and_confidentiality(documents, baskets, mission, make_subtask):
    mission.domain = documents
    mission.save()
    st = make_subtask(kind="extraction")
    names = [m.name for m in router.candidates(st)]
    assert names == ["glm-ocr:latest", "qwen3.5:9b", "claude-opus-5-5"]  # ordre du domaine, jamais le cloud
    assert router.confidential(st)
    frontend = make_subtask(kind="frontend")  # règle globale « cloud », mais domaine confidentiel
    assert "cloud" not in [m.basket for m in router.candidates(frontend)]


def test_inactive_domain_is_ignored(documents, baskets, mission, make_subtask):
    documents.active = False
    documents.save()
    mission.domain = documents
    mission.save()
    assert not router.confidential(make_subtask(kind="summary"))


def test_tool_subtask_goes_to_cpu_queue(baskets, tool_models, make_subtask, mocker):
    spy = mocker.patch.object(tasks.run_subtask, "apply_async")
    tasks.dispatch(make_subtask(kind="pdf_text"))
    assert spy.call_args.kwargs["queue"] == "celery"


def test_domain_agents_restrict_planner_pool(documents, baskets):
    a = Agent.objects.create(slug="extractor", system_prompt="x", kinds=["extraction"])
    Agent.objects.create(slug="autre", system_prompt="y", kinds=["extraction"])
    assert services.agents.for_kind("extraction") .slug == "autre"  # ordre alphabétique sans domaine
    documents.agents.add(a)
    assert services.agents.for_kind("extraction", documents) == a
    assert "autre" not in services.agents.catalog(documents)


# --- Fichiers -----------------------------------------------------------

def test_planner_block_describes_inputs(mission):
    put_input(mission, "facture.pdf", make_pdf(INVOICE))
    put_input(mission, "scan.pdf", make_pdf(None))
    block = missionfiles.planner_block(mission.pk)
    assert "input/facture.pdf (pdf" in block and "1 page(s), 1 avec texte" in block
    assert "input/scan.pdf" in block and "OCR nécessaire" in block


def test_attachments_text_vs_vision(mission):
    pdf = put_input(mission, "facture.pdf", make_pdf(INVOICE))
    root = artifacts.mission_dir(mission.pk)
    text, images = missionfiles.attachments([pdf], root, vision=False)
    assert "Total TTC : 1 234,56 EUR" in text and images == []
    text, images = missionfiles.attachments([pdf], root, vision=True)
    assert len(images) == 1 and "1 page(s) sur 1 jointes en images" in text


def test_parse_output_json_and_fallback():
    ok = json.dumps({"result": "Extrait", "files": [{"name": "../f.json", "content": "{}"},
                                                    {"name": "work/texte/entree.txt", "content": "recopie"}]})
    assert missionfiles.parse_output(ok, ["f.json"]) == ("Extrait", [("f.json", "{}")])  # fichiers non attendus écartés
    assert missionfiles.parse_output("texte libre", ["f.json"]) == ("texte libre", [("f.json", "texte libre")])
    assert missionfiles.parse_output("texte libre", ["a", "b"]) == ("texte libre", [])


def test_write_outputs_stays_in_mission(mission):
    written = missionfiles.write_outputs(mission.pk, "t1", [("../../evil.txt", "x"), ("ok.json", "{}")])
    assert written == ["work/t1/evil.txt", "work/t1/ok.json"]
    assert not (artifacts.mission_dir(mission.pk).parent / "evil.txt").exists()


def test_execution_with_files_and_json_output(documents, baskets, mission, make_subtask, llm):
    mission.domain = documents
    mission.save()
    put_input(mission, "facture.pdf", make_pdf(INVOICE))
    st = make_subtask(kind="extraction", inputs=["input/facture.pdf"], outputs=["facture.json"])
    llm.push("local", {"result": "Champs extraits", "files": [{"name": "facture.json", "content": '{"total": 1234.56}'}]})
    st = services.execute_subtask(st)
    call = llm.calls[0]
    assert call["model"] == "glm-ocr:latest" and len(call["images"]) == 1  # modèle de vision : page en image
    assert call["schema"]["properties"]["files"]["items"]["properties"]["name"]["enum"] == ["facture.json"]
    assert "Fichiers à produire : facture.json" in call["prompt"]
    assert (artifacts.mission_dir(mission.pk) / "work/t1/facture.json").read_text() == '{"total": 1234.56}'
    assert st.status == SubTaskStatus.TO_REVIEW and "work/t1/facture.json" in st.result

    llm.push("claude", OK)
    services.review_subtask(st)
    assert '{"total": 1234.56}' in llm.calls[-1]["prompt"]  # Claude relit aussi le contenu des fichiers


def test_text_model_gets_pdf_text(baskets, mission, make_subtask, llm):
    put_input(mission, "facture.pdf", make_pdf(INVOICE))
    llm.push("local", "résumé")
    services.execute_subtask(make_subtask(kind="summary"))  # sans `inputs` ni dépendance : toutes les entrées
    assert "Dupont SARL" in llm.calls[0]["prompt"] and llm.calls[0]["images"] is None


def test_tool_execution_done_without_review(baskets, tool_models, mission, make_subtask):
    put_input(mission, "facture.pdf", make_pdf(INVOICE))
    st = services.execute_subtask(make_subtask(kind="pdf_text", inputs=["input/facture.pdf"]))
    assert st.status == SubTaskStatus.DONE and st.model.name == "tool:pdf_text"
    log = CallLog.objects.get()
    assert log.basket == "tool" and log.cost_usd == 0 and "[fichiers : facture.pdf]" in log.prompt


def test_scanned_pdf_falls_back_from_tools_to_vision(documents, baskets, mission, make_subtask, llm, mocker):
    mission.domain = documents
    mission.save()
    mocker.patch("orchestrator.tools.shutil.which", return_value=None)  # pas de Tesseract
    put_input(mission, "scan.pdf", make_pdf(None))
    llm.push("local", "Texte lu sur la page")
    st = services.execute_subtask(make_subtask(kind="ocr", inputs=["input/scan.pdf"]))
    assert st.model.name == "glm-ocr:latest" and st.status == SubTaskStatus.TO_REVIEW
    assert [c.model_name for c in CallLog.objects.order_by("id")] == ["tool:pdf_text", "tool:pdf_ocr", "glm-ocr:latest"]


def test_vision_model_reads_one_scanned_document_per_call(documents, baskets, mission, make_subtask, llm, mocker):
    """Constaté en réel : glm-ocr recevant 2 scans n'en lisait qu'un seul et perdait l'autre."""
    mission.domain = documents
    mission.save()
    mocker.patch("orchestrator.tools.shutil.which", return_value=None)  # pas de Tesseract
    put_input(mission, "a-scan.pdf", make_pdf(None))
    put_input(mission, "b-scan.pdf", make_pdf(None))
    llm.push("local", "Texte A", "Texte B")
    st = services.execute_subtask(make_subtask(kind="ocr", inputs=["input/a-scan.pdf", "input/b-scan.pdf"]))
    vision = [c for c in llm.calls if c["model"] == "glm-ocr:latest"]
    assert len(vision) == 2 and all(len(c["images"]) == 1 for c in vision)
    assert "a-scan.pdf" in vision[0]["prompt"] and "b-scan.pdf" not in vision[0]["prompt"]
    assert st.status == SubTaskStatus.TO_REVIEW
    assert st.result == "### input/a-scan.pdf\nTexte A\n\n### input/b-scan.pdf\nTexte B"


def test_plan_wildcards_and_placeholders(mission, make_subtask):
    """Constaté en réel : Claude planifie « input/*.pdf » et « <nom_pdf>.txt »."""
    from orchestrator.planning import clean_inputs, clean_outputs

    assert clean_inputs(["input/*.pdf", "work/t1/<nom_pdf>.txt", "../etc/passwd", "autre/x"]) == ["input/*.pdf", "work/t1/*.txt"]
    assert clean_outputs(["<nom_pdf>.json", "*.txt", "dossier/ok.json", "verification.md"]) == ["ok.json", "verification.md"]
    put_input(mission, "a.pdf", make_pdf(INVOICE))
    put_input(mission, "b.pdf", make_pdf(INVOICE))
    put_input(mission, "note.txt", b"x")
    st = make_subtask(inputs=["input/*.pdf"])
    assert [f.name for f in missionfiles.subtask_files(st)] == ["a.pdf", "b.pdf"]
    assert missionfiles.subtask_files(make_subtask(ref="t9", inputs=["input/*.zip"])) == []


def test_publish_and_zip(baskets, mission, make_subtask):
    mission.result = "Livrable final"
    mission.save()
    st = make_subtask(status=SubTaskStatus.DONE)
    missionfiles.write_outputs(mission.pk, st.ref, [("facture.json", "{}")])
    make_subtask(status=SubTaskStatus.FAILED, ref="x")
    missionfiles.write_outputs(mission.pk, "x", [("rejete.json", "{}")])
    missionfiles.publish(mission)
    out = artifacts.mission_dir(mission.pk) / "output"
    assert (out / "livrable.md").read_text() == "Livrable final" and (out / st.ref / "facture.json").exists()
    assert not (out / "x").exists()  # seuls les livrables validés
    names = zipfile.ZipFile(missionfiles.zip_area(mission.pk)).namelist()
    assert sorted(names) == ["livrable.md", f"{st.ref}/facture.json"]


# --- Plan avec fichiers et domaine ----------------------------------------

PLAN_FILES = {"subtasks": [
    {"ref": "texte", "kind": "pdf_text", "instruction": "Extrais le texte", "acceptance": "", "sensitive": False,
     "depends_on": [], "inputs": ["input/facture.pdf", "../etc/passwd"], "outputs": []},
    {"ref": "champs", "kind": "extraction", "instruction": "Champs en JSON", "acceptance": "JSON valide",
     "sensitive": False, "depends_on": ["texte"], "inputs": ["work/texte/facture.txt"], "outputs": ["dir/facture.json"]},
]}


def test_plan_with_files_and_domain(documents, baskets, mission, llm):
    a = Agent.objects.create(slug="extractor", system_prompt="x", kinds=["extraction"])
    documents.agents.add(a)
    mission.domain = documents
    mission.save()
    put_input(mission, "facture.pdf", make_pdf(INVOICE))
    llm.push("claude", PLAN_FILES)
    services.plan_mission(mission)
    system = llm.calls[0]["system"]
    assert "input/facture.pdf" in system and "tool:pdf_text" in system and "Domaine de la mission : Documents" in system
    assert "aucun envoi au cloud" in system
    texte, champs = mission.subtasks.order_by("position")
    assert texte.inputs == ["input/facture.pdf"]  # chemin hors mission retiré
    assert champs.outputs == ["facture.json"] and champs.agent == a


@pytest.mark.django_db(transaction=True)
def test_full_documents_mission(api, documents, baskets, llm):
    """Dépôt d'un PDF, outil d'extraction, modèle local qui structure, relecture Claude, livrable dans output/."""
    a = Agent.objects.create(slug="extractor", system_prompt="Extrais.", kinds=["extraction"],
                             default_model=baskets["local"])
    documents.agents.add(a)
    llm.push("claude", PLAN_FILES)
    upload = SimpleUploadedFile("facture.pdf", make_pdf(INVOICE), content_type="application/pdf")
    r = api.post("/api/missions/", {"prompt": "Extrais les champs de la facture", "domain": "documents",
                                    "files": [upload]}, format="multipart")
    assert r.status_code == 201, r.json()
    mid = r.json()["id"]
    m = Mission.objects.get(pk=mid)
    assert m.status == MissionStatus.PLANNED and m.client.slug == "default" and m.domain == documents

    llm.push("local", {"result": "OK", "files": [{"name": "facture.json", "content": '{"total": "1 234,56"}'}]})
    llm.push("claude", OK, "Livrable : facture FA-2026-042, total 1 234,56 EUR")
    api.post(f"/api/missions/{mid}/run/")
    m.refresh_from_db()
    assert m.status == MissionStatus.DONE, m.error
    assert [c["basket"] for c in llm.calls] == ["claude", "local", "claude", "claude"]  # plan, structurer, relire, assembler
    assert "Dupont SARL" in llm.calls[1]["prompt"]  # le texte extrait par l'outil est transmis
    zipped = zipfile.ZipFile(io.BytesIO(b"".join(api.get(f"/api/missions/{mid}/files/zip/").streaming_content)))
    assert {"livrable.md", "texte/facture.txt", "champs/facture.json"} <= set(zipped.namelist())


# --- API ------------------------------------------------------------------

def test_upload_rules(api, mission, settings):
    upload = lambda name="a.txt", data=b"x": SimpleUploadedFile(name, data)  # noqa: E731
    r = api.post(f"/api/missions/{mission.pk}/files/upload/", {"files": [upload("../../x.txt")]}, format="multipart")
    assert r.status_code == 201 and r.json()["saved"] == ["input/x.txt"]
    assert api.post(f"/api/missions/{mission.pk}/files/upload/", {}, format="multipart").status_code == 400
    settings.MAX_UPLOAD_MB = 0
    assert api.post(f"/api/missions/{mission.pk}/files/upload/", {"files": [upload()]}, format="multipart").status_code == 400
    mission.status = MissionStatus.RUNNING
    mission.save()
    settings.MAX_UPLOAD_MB = 50
    assert api.post(f"/api/missions/{mission.pk}/files/upload/", {"files": [upload()]}, format="multipart").status_code == 409


def test_mission_client_domain_immutable(api, documents, mission):
    Client.objects.create(slug="acme", name="Acme")
    r = api.post("/api/missions/", {"prompt": "x", "client": "acme", "domain": "documents"}, format="json")
    assert r.status_code == 201 and r.json()["client_name"] == "Acme" and r.json()["domain_name"] == "Documents"
    assert api.patch(f"/api/missions/{r.json()['id']}/", {"domain": None}, format="json").status_code == 400
    assert api.post("/api/missions/", {"prompt": "x", "domain": "inconnu"}, format="json").status_code == 400


def test_domains_and_clients_api(api, baskets, tool_models):
    r = api.post("/api/domains/", {"slug": "code", "name": "Code", "rules": {"Tests": "local"},
                                   "preferred": [baskets["local"].pk, tool_models["pdf_text"].pk]}, format="json")
    assert r.status_code == 201, r.json()
    assert r.json()["rules"] == {"tests": "local"} and r.json()["preferred"] == [baskets["local"].pk, tool_models["pdf_text"].pk]
    did = r.json()["id"]
    r = api.patch(f"/api/domains/{did}/", {"preferred": [tool_models["pdf_text"].pk]}, format="json")
    assert [p["name"] for p in r.json()["preferred_models"]] == ["tool:pdf_text"]
    assert api.post("/api/domains/", {"slug": "x", "name": "X", "rules": {"a": "gpu"}}, format="json").status_code == 400
    assert api.post("/api/domains/", {"slug": "y", "name": "Y", "preferred": [999]}, format="json").status_code == 400
    assert api.post("/api/clients/", {"name": "Société Générale d'Essai"}, format="json").json()["slug"] == "societe-generale-dessai"


def test_import_repository_domain(baskets, tool_models):
    AIModel.objects.create(name="glm-ocr:latest", basket="local", vision=True)
    call_command("import_agents", str(REPO / "agents"), stdout=StringIO())
    out = StringIO()
    call_command("import_domains", str(REPO / "domains"), stdout=out)
    d = Domain.objects.get(slug="documents")
    assert d.cloud_allowed is False and d.rules["ocr"] == "tool"
    assert sorted(d.agents.values_list("slug", flat=True)) == ["extractor", "ocr-reader", "summarizer"]
    assert [p.model.name for p in d.preferred.all()][:3] == ["tool:pdf_text", "tool:pdf_ocr", "glm-ocr:latest"]
    assert "minicpm-v4.5:latest" in out.getvalue()  # absent des paniers du test : signalé
    assert [t["slug"] for t in d.templates][:2] == ["extraire-facture", "resumer-document"]
    assert all(t["name"] and t["prompt"] for t in d.templates)
    call_command("import_domains", "--if-empty", stdout=out)
    assert "import ignoré" in out.getvalue()


def test_run_mission_cli_with_input_folder(documents, baskets, llm, tmp_path):
    folder = tmp_path / "factures"
    folder.mkdir()
    (folder / "facture.pdf").write_bytes(make_pdf(INVOICE))
    (folder / ".cache").write_text("ignoré")
    llm.push("claude", PLAN_FILES)
    out = StringIO()
    call_command("run_mission", "Extrais les champs", "--input", str(folder), "--domain", "documents",
                 "--client", "acme", "--plan-only", stdout=out)
    m = Mission.objects.get()
    assert m.domain == documents and m.client.slug == "acme"
    assert [f["path"] for f in artifacts.list_files(m.pk)] == ["input/facture.pdf"]
    assert "1 fichier(s) joint(s) : facture.pdf" in out.getvalue()
    with pytest.raises(Exception, match="Domaine inconnu"):
        call_command("run_mission", "x", "--domain", "absent", stdout=StringIO())


def test_tools_before_agent_preferred_model(documents, baskets, mission, make_subtask):
    """Régression (essai réel) : l'agent ocr-reader préfère glm-ocr, mais les outils passent avant."""
    vision = AIModel.objects.get(name="glm-ocr:latest")
    agent = Agent.objects.create(slug="ocr-reader", system_prompt="Lis.", kinds=["ocr"], default_model=vision)
    mission.domain = documents
    mission.save()
    names = [m.name for m in router.candidates(make_subtask(kind="ocr", agent=agent))]
    assert names[:3] == ["tool:pdf_text", "tool:pdf_ocr", "glm-ocr:latest"]
    forced = [m.name for m in router.candidates(make_subtask(kind="ocr", agent=agent, model=vision))]
    assert forced[0] == "glm-ocr:latest"  # un modèle forcé à la main reste prioritaire


def test_test_pdf_generator_escapes_once(tmp_path):
    p = tmp_path / "f.pdf"
    p.write_bytes(make_pdf(["Tasses porcelaine (x6)"]))
    assert tools.extract_pdf_text(p) == ["Tasses porcelaine (x6)"]


def test_files_stored_under_mission_client(db, admin_user):
    acme = Client.objects.create(slug="acme", name="Acme")
    m = Mission.objects.create(prompt="x", client=acme, owner=admin_user)
    assert artifacts.mission_dir(m.pk).parts[-2:] == ("acme", str(m.pk))
    assert artifacts.mission_dir(999999).parts[-2] == "default"


def test_domain_templates_api(api, baskets):
    tpl = [{"name": "Résumé court", "prompt": "Résume le document."}, {"slug": "autre", "name": "Autre", "prompt": "x"}]
    r = api.post("/api/domains/", {"slug": "docs", "name": "Docs", "templates": tpl}, format="json")
    assert r.status_code == 201, r.json()
    assert [t["slug"] for t in r.json()["templates"]] == ["resume-court", "autre"]
    did = r.json()["id"]
    # une modification sans « templates » (page Domaines) les conserve
    assert len(api.patch(f"/api/domains/{did}/", {"name": "Docs 2"}, format="json").json()["templates"]) == 2
    for bad in ([{"name": "Sans consigne"}], [{"name": "A", "prompt": "x"}, {"name": "A", "prompt": "y"}], "texte", [3]):
        assert api.patch(f"/api/domains/{did}/", {"templates": bad}, format="json").status_code == 400
