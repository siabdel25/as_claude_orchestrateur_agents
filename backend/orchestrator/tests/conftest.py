import json

import pytest

from orchestrator.connectors import CallResult, ConnectorError
from orchestrator.models import AIModel, Mission, SubTask

TEST_ROUTING = """
rules: {tests: local, review: local, summary: local, code: local, frontend: cloud, big_context: cloud}
default: local
fallback: [local, cloud, claude]
budget: {default_mission_usd: 1}
"""


@pytest.fixture(autouse=True)
def routing_file(tmp_path, settings):
    """Chaque test a sa copie de routing.yaml (sans section baskets : la base fait foi) ; le vrai fichier n'est jamais écrit."""
    from orchestrator import routing_config

    p = tmp_path / "config" / "routing.yaml"
    p.parent.mkdir()
    p.write_text(TEST_ROUTING)
    settings.ROUTING_FILE = str(p)
    routing_config.reset_cache()
    yield p
    routing_config.reset_cache()


@pytest.fixture(autouse=True)
def isolated_artifacts(tmp_path, settings):
    """Fichiers des missions et workflows dans un dossier temporaire ; état GPU remis à zéro."""
    from orchestrator.connectors import gpu

    settings.ARTIFACTS_DIR = str(tmp_path / "artifacts")
    settings.WORKFLOWS_DIR = str(tmp_path / "workflows")
    settings.COMFY_URL = ""
    gpu.reset()
    yield
    gpu.reset()


@pytest.fixture
def admin_user(db):
    from django.contrib.auth import get_user_model

    return get_user_model().objects.create_superuser("admin", password="motdepasse-admin-123")


@pytest.fixture
def user(db):
    from django.contrib.auth import get_user_model

    return get_user_model().objects.create_user("alice", password="motdepasse-alice-123")


@pytest.fixture
def api(admin_user):
    """Client API connecté en administrateur (voit tout, peut tout modifier)."""
    from rest_framework.test import APIClient

    client = APIClient()
    client.force_authenticate(admin_user)
    return client


@pytest.fixture
def baskets(db):
    return {
        "claude": AIModel.objects.create(name="claude-opus-5-5", basket="claude", cost_in=4, cost_out=20, priority=10),
        "cloud": AIModel.objects.create(name="deepseek/deepseek-v4.1-flash", basket="cloud", cost_in=1, cost_out=2),
        "local": AIModel.objects.create(name="qwen3.5:9b", basket="local"),
    }


@pytest.fixture
def mission(admin_user):
    return Mission.objects.create(prompt="Écris une fonction slugify et ses tests", budget_usd=1, owner=admin_user)


@pytest.fixture
def make_subtask(mission):
    counter = {"n": 0}

    def _make(**kw):
        counter["n"] += 1
        defaults = {"ref": f"t{counter['n']}", "kind": "tests", "instruction": "Fais X", "position": counter["n"]}
        defaults.update(kw)
        return SubTask.objects.create(mission=kw.pop("mission", mission), **defaults)

    return _make


class FakeLLM:
    """Remplace connectors.call. Chaque panier a une file de réponses (str, dict JSON ou exception)."""

    def __init__(self):
        self.queues = {"claude": [], "cloud": [], "local": []}
        self.calls = []

    def push(self, basket, *items):
        self.queues[basket].extend(items)
        return self

    def __call__(self, basket, model, system, prompt, *, json_schema=None, effort=None, num_ctx=None, workdir=None,
                 files=None, images=None):
        if basket == "tool":  # les outils (sans IA) s'exécutent pour de vrai
            from orchestrator.tools import call_tool

            return call_tool(model, files=files, workdir=workdir)
        self.calls.append(
            {"basket": basket, "model": model, "system": system, "prompt": prompt, "schema": json_schema, "num_ctx": num_ctx,
             "workdir": workdir, "files": files, "images": images}
        )
        if not self.queues[basket]:
            raise AssertionError(f"Appel inattendu au panier {basket} ({model})")
        item = self.queues[basket].pop(0)
        if isinstance(item, Exception):
            raise item
        text = json.dumps(item) if isinstance(item, (dict, list)) else item
        return CallResult(text, 1000, 500, model)

    def baskets_called(self):
        return [c["basket"] for c in self.calls]


@pytest.fixture
def llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr("orchestrator.connectors.call", fake)
    return fake


@pytest.fixture
def down():
    return ConnectorError("service injoignable")
