"""Démo : commande `seed_demo` (clients fictifs, utilisatrice de test, mission préchargée hors ligne)."""
import json
from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError

from orchestrator import artifacts
from orchestrator.models import CallLog, Client, Domain, Mission, MissionStatus, SubTaskStatus

from .pdfs import make_pdf

EXPECTED = [
    {"numero": "FA-2026-201", "date": "05/11/2026", "client": "Café des Arts", "total_ht": 100.0, "tva": 20.0,
     "total_ttc": 120.0, "echeance": "05/12/2026", "fichier": "FA-2026-201.pdf"},
    {"numero": "FA-2026-202", "date": "09/11/2026", "client": "Garage Delmas", "total_ht": 1000.0, "tva": 200.0,
     "total_ttc": 1200.0, "echeance": "09/12/2026", "fichier": "FA-2026-202-scan.pdf"},
]


@pytest.fixture
def data(tmp_path):
    d = tmp_path / "demo"
    (d / "factures").mkdir(parents=True)
    (d / "attendu").mkdir()
    (d / "factures" / "FA-2026-201.pdf").write_bytes(make_pdf(["Facture FA-2026-201"]))
    (d / "factures" / "FA-2026-202-scan.pdf").write_bytes(make_pdf(None))
    (d / "attendu" / "factures.json").write_text(json.dumps(EXPECTED), encoding="utf-8")
    return d


@pytest.fixture
def admin(db):
    return get_user_model().objects.create_superuser("admin", password="x" * 14)


def seed(data, *args):
    out = StringIO()
    call_command("seed_demo", "--data", str(data), *args, stdout=out)
    return out.getvalue()


def test_seed_demo_creates_preloaded_mission(data, admin, db):
    Domain.objects.create(slug="documents", name="Documents")
    seed(data)
    m = Mission.objects.get()
    assert m.status == MissionStatus.DONE and m.owner == admin and m.domain.slug == "documents"
    assert m.prompt.startswith("[DÉMO préchargée]") and "Total TTC : 1 320,00 EUR" in m.result
    assert [(s.ref, s.status) for s in m.subtasks.all()] == [(r, SubTaskStatus.DONE) for r in ("texte", "ocr", "champs")]
    root = artifacts.mission_dir(m.pk)
    assert sorted(p.name for p in (root / "input").iterdir()) == ["FA-2026-201.pdf", "FA-2026-202-scan.pdf"]
    rows = json.loads((root / "output" / "champs" / "factures.json").read_text(encoding="utf-8"))
    assert [r["numero"] for r in rows] == ["FA-2026-201", "FA-2026-202"] and "fichier" not in rows[0]
    assert (root / "output" / "livrable.md").exists()
    assert not CallLog.objects.exists()  # rien de simulé dans le journal d'appels
    assert {c.name for c in Client.objects.all()} >= {"Verdier Équipements Pro (démo)", "Cabinet Lemaire (démo)"}


def test_seed_demo_is_idempotent_and_force_recreates(data, admin, db):
    seed(data)
    assert "déjà présente" in seed(data)
    assert Mission.objects.count() == 1
    first = Mission.objects.get().pk
    seed(data, "--force")
    assert Mission.objects.count() == 1 and Mission.objects.get().pk != first


def test_seed_demo_guest_user(data, admin, db, monkeypatch):
    monkeypatch.setenv("HARNESS_DEMO_USER", "alice")
    monkeypatch.setenv("HARNESS_DEMO_PASSWORD", "un-mot-de-passe-long")
    seed(data)
    alice = get_user_model().objects.get(username="alice")
    assert not alice.is_staff and not alice.is_superuser and alice.check_password("un-mot-de-passe-long")
    assert not alice.missions.exists()  # elle ne voit pas la mission de l'administrateur
    monkeypatch.setenv("HARNESS_DEMO_PASSWORD", "court")
    get_user_model().objects.filter(username="alice").delete()
    assert "non créée" in seed(data, "--force")


def test_seed_demo_errors(tmp_path, db):
    with pytest.raises(CommandError, match="Données de démo absentes"):
        call_command("seed_demo", "--data", str(tmp_path))


def test_seed_demo_needs_admin(data, db):
    with pytest.raises(CommandError, match="Aucun administrateur"):
        call_command("seed_demo", "--data", str(data))
