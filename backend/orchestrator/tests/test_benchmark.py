"""P2 — Missions de référence : notation, exécution (plan fixe), historique, commande, API."""
import json
from io import StringIO
from pathlib import Path

import pytest
import yaml
from django.core.management import call_command

from orchestrator import benchmark
from orchestrator.models import Agent, AIModel, BenchmarkRun, CallLog, Domain, DomainModel

from .pdfs import make_pdf

REPO_CASES = Path(__file__).resolve().parents[2] / "config" / "benchmarks"
EXPECTED = [
    {"numero": "FA-1", "date": "03/10/2026", "client": "Dupont SARL", "total_ttc": 108.0},
    {"numero": "FA-2", "date": "07/10/2026", "client": "Martin & Fils", "total_ttc": 1234.56},
]


def test_value_normalization():
    assert benchmark.same(1234.56, "1 234,56 EUR") and benchmark.same(108.0, 108) and benchmark.same(108.0, "108,00 €")
    assert not benchmark.same(108.0, "109") and not benchmark.same(108.0, None) and not benchmark.same(1.0, True)
    assert benchmark.same("03/10/2026", "2026-10-03") and benchmark.same("Dupont SARL", "  dupont   sarl ")


def test_score_json_fields_and_errors():
    produced = {"factures": [
        {"numero": "FA-2", "date": "07/10/2026", "client": "Martin & Fils", "total_ttc": "1 234,56"},
        {"numero": "FA-1", "date": "03/10/2026", "client": "Dupont", "total_ttc": 108},
    ]}
    score, details = benchmark.score_json(EXPECTED, produced, "numero")
    assert score == 7 / 8 and details["correct"] == 7
    assert details["errors"] == [{"record": "FA-1", "field": "client", "expected": "Dupont SARL", "got": "Dupont"}]
    score, details = benchmark.score_json(EXPECTED, [EXPECTED[0]], "numero")
    assert score == 0.5 and details["errors"][0]["got"] == "(enregistrement absent)"


@pytest.fixture
def case_dir(tmp_path, settings):
    settings.BENCHMARKS_DIR = str(tmp_path / "benchmarks")
    d = tmp_path / "benchmarks" / "documents" / "deux"
    (d / "input").mkdir(parents=True)
    (d / "input" / "FA-1.pdf").write_bytes(make_pdf(["FACTURE FA-1", "Client : Dupont SARL", "Total TTC : 108,00 EUR"]))
    (d / "expected.json").write_text(json.dumps(EXPECTED[:1]))
    (d / "case.yaml").write_text(yaml.safe_dump({
        "name": "deux", "description": "test", "prompt": "Extrais les champs",
        "expected": {"type": "json", "file": "expected.json", "output": "factures.json", "key": "numero"},
        "plan": [
            {"ref": "texte", "kind": "pdf_text", "instruction": "Texte", "inputs": ["input/FA-1.pdf"]},
            {"ref": "champs", "kind": "extraction", "instruction": "Champs", "depends_on": ["texte"],
             "inputs": ["work/texte"], "outputs": ["factures.json"]},
        ],
    }, allow_unicode=True))
    return d


@pytest.fixture
def documents_setup(baskets, admin_user):
    tool = AIModel.objects.create(name="tool:pdf_text", basket="tool")
    d = Domain.objects.create(slug="documents", name="Documents", cloud_allowed=False)
    DomainModel.objects.create(domain=d, model=tool, rank=0)
    Agent.objects.create(slug="extractor", system_prompt="Extrais.", kinds=["extraction"], default_model=baskets["local"])
    return d


def good_answer(client="Dupont SARL"):
    rec = dict(EXPECTED[0], client=client)
    return {"result": "ok", "files": [{"name": "factures.json", "content": json.dumps([rec])}]}


def test_run_case_fixed_plan_without_review(case_dir, documents_setup, llm):
    llm.push("local", good_answer())
    case = benchmark.load_cases("documents")[0]
    run = benchmark.run_case(case, review=False)
    assert run.ok and run.score == 1.0 and run.fixed_plan and not run.review
    assert run.config == {"texte": "tool:pdf_text", "champs": "qwen3.5:9b"}
    assert "Dupont SARL" in llm.calls[0]["prompt"]  # le texte de l'outil (dossier work/texte) est transmis
    assert run.mission.owner.is_superuser and run.mission.client.slug == "benchmark"
    assert not CallLog.objects.filter(basket="claude").exists()  # ni relecture ni assemblage


def test_run_case_with_review_counts_corrections(case_dir, documents_setup, llm):
    from .test_services import OK, REDO

    llm.push("local", good_answer("Dupont"), good_answer())
    llm.push("claude", REDO, OK, "livrable")
    run = benchmark.run_case(benchmark.load_cases("documents", "deux")[0])
    assert run.ok and run.score == 1.0 and run.corrections == 1 and run.cost_usd > 0


def test_missing_output_scores_zero(case_dir, documents_setup, llm):
    llm.push("local", "pas de JSON du tout")  # repli texte : un seul fichier attendu -> contenu brut
    run = benchmark.run_case(benchmark.load_cases("documents")[0], review=False)
    assert run.score == 0.0 and "JSON" in run.details["error"]


def test_text_case_graded_by_claude(tmp_path, settings, baskets, admin_user, llm):
    settings.BENCHMARKS_DIR = str(tmp_path)
    d = tmp_path / "code" / "resume"
    d.mkdir(parents=True)
    (d / "case.yaml").write_text(yaml.safe_dump({"name": "resume", "prompt": "Résume",
                                                 "expected": {"type": "text", "criteria": "Deux phrases, exact"},
                                                 "plan": [{"ref": "r", "kind": "summary", "instruction": "Résume"}]}))
    llm.push("local", "Un résumé.")
    llm.push("claude", {"score": 7, "justification": "Correct mais court"})
    run = benchmark.run_case(benchmark.load_cases("code")[0], review=False)
    assert run.score == 0.7 and run.details["justification"] == "Correct mais court"
    assert CallLog.objects.filter(role="grade").count() == 1


def test_command_and_history(case_dir, documents_setup, llm, api):
    llm.push("local", good_answer("Dupont"), good_answer())
    out = StringIO()
    call_command("run_benchmark", "documents", "--no-review", stdout=out)
    assert "score 75 %" in out.getvalue() and "client : attendu 'Dupont SARL', obtenu 'Dupont'" in out.getvalue()
    call_command("run_benchmark", "documents", "--no-review", stdout=out)
    assert "score 100 % (+25 pts vs" in out.getvalue()
    data = api.get("/api/benchmarks/", {"domain": "documents"}).json()
    assert [r["score"] for r in data] == [1.0, 0.75]
    with pytest.raises(Exception, match="Aucune mission de référence"):
        call_command("run_benchmark", "inconnu", stdout=out)


def test_repository_case_is_consistent():
    case = benchmark.load_cases("documents", "factures")[0] if (REPO_CASES / "documents").is_dir() else None
    assert case is not None
    expected = json.loads((case.path / "expected.json").read_text())
    assert len(expected) == 5 and {e["numero"] for e in expected} == {f"FA-2026-10{i}" for i in range(1, 6)}
    inputs = sorted(p.name for p in (case.path / "input").iterdir())
    assert len(inputs) == 5 and sum("scan" in n for n in inputs) == 2
    for st in case.data["plan"]:
        for i in st.get("inputs", []):
            assert i.startswith("work/") or (case.path / i).is_file()
    assert BenchmarkRun.objects.model._meta.get_field("score").null


@pytest.fixture(autouse=True)
def _repo_cases(settings, request):
    if request.node.name == "test_repository_case_is_consistent":
        settings.BENCHMARKS_DIR = str(REPO_CASES)
