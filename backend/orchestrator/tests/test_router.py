import os

import pytest

from orchestrator import router


@pytest.fixture
def write_routing(routing_file):
    def _write(text):
        routing_file.write_text(text)
        st = routing_file.stat()
        os.utime(routing_file, (st.st_atime, st.st_mtime + 1))  # garantit un nouveau mtime
        return routing_file

    return _write


def names(models):
    return [m.basket for m in models]


def test_default_chain_local_cloud_claude(baskets, make_subtask):
    assert names(router.candidates(make_subtask(kind="tests"))) == ["local", "cloud", "claude"]


def test_frontend_starts_in_cloud(baskets, make_subtask):
    assert names(router.candidates(make_subtask(kind="frontend"))) == ["cloud", "claude"]


def test_unknown_kind_uses_default(baskets, make_subtask):
    assert names(router.candidates(make_subtask(kind="poetry"))) == ["local", "cloud", "claude"]


def test_sensitive_never_goes_to_cloud(baskets, make_subtask):
    assert names(router.candidates(make_subtask(kind="frontend", sensitive=True))) == ["local", "claude"]
    assert names(router.candidates(make_subtask(kind="tests", sensitive=True))) == ["local", "claude"]


def test_forced_cloud_model_ignored_when_sensitive(baskets, make_subtask):
    st = make_subtask(kind="tests", sensitive=True, model=baskets["cloud"])
    assert "cloud" not in names(router.candidates(st))


def test_forced_model_comes_first(baskets, make_subtask):
    st = make_subtask(kind="tests", model=baskets["cloud"])
    assert names(router.candidates(st)) == ["cloud", "claude"]


def test_inactive_models_skipped(baskets, make_subtask):
    baskets["local"].active = False
    baskets["local"].save()
    assert names(router.candidates(make_subtask(kind="tests"))) == ["cloud", "claude"]


def test_priority_inside_basket(baskets, make_subtask):
    from orchestrator.models import AIModel

    better = AIModel.objects.create(name="qwen2.5-coder:14b", basket="local", priority=1)
    assert router.candidates(make_subtask(kind="tests"))[0] == better


def test_rules_reloaded_when_file_changes(baskets, make_subtask, write_routing):
    p = write_routing("rules: {tests: cloud}\ndefault: local\nfallback: [local, cloud, claude]\n")
    assert names(router.candidates(make_subtask(kind="tests")))[0] == "cloud"
    p.write_text("rules: {tests: claude}\ndefault: local\nfallback: [local, cloud, claude]\n")
    st = p.stat()
    os.utime(p, (st.st_atime, st.st_mtime + 5))
    assert names(router.candidates(make_subtask(kind="tests"))) == ["claude"]


def test_basket_outside_fallback_order(baskets, make_subtask, write_routing):
    write_routing("rules: {tests: claude}\ndefault: local\nfallback: [local, cloud]\n")
    assert names(router.candidates(make_subtask(kind="tests"))) == ["claude", "local", "cloud"]


@pytest.mark.parametrize(
    "text",
    [
        "rules: {tests: gpu}\n",
        "default: nowhere\n",
        "fallback: [local, local]\n",
        "- not a dict\n",
    ],
)
def test_invalid_rules_rejected(db, write_routing, text):
    write_routing(text)
    with pytest.raises(router.RoutingError):
        router.load_rules()


def test_lead_model_required(db):
    with pytest.raises(router.RoutingError):
        router.lead_model()
