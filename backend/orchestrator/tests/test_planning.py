import json

import pytest

from orchestrator.planning import PlanError, parse_plan, parse_review

ITEM = {"ref": "t1", "kind": "Tests", "instruction": "Écris les tests", "acceptance": "", "sensitive": False, "depends_on": []}


def test_plan_object_form():
    plan = parse_plan(json.dumps({"subtasks": [ITEM]}))
    assert plan[0]["kind"] == "tests" and plan[0]["ref"] == "t1"


def test_plan_list_form_in_code_fence():
    text = '```json\n[{"kind": "summary", "instruction": "Résume"}]\n```'
    plan = parse_plan(text)
    assert plan == [{"ref": "t1", "kind": "summary", "instruction": "Résume", "acceptance": "", "sensitive": False,
                     "depends_on": [], "inputs": [], "outputs": []}]


def test_plan_with_leading_prose():
    plan = parse_plan('Voici le plan :\n[{"kind": "big context!", "instruction": "Lis tout"}]')
    assert plan[0]["kind"] == "big_context"


@pytest.mark.parametrize(
    "text, message",
    [
        ("pas du json", "JSON"),
        ("[]", "au moins une"),
        ('[{"kind": "x", "instruction": ""}]', "consigne vide"),
        ('[{"ref": "a", "kind": "x", "instruction": "i"}, {"ref": "a", "kind": "x", "instruction": "j"}]', "double"),
        ('[{"ref": "a", "kind": "x", "instruction": "i", "depends_on": ["z"]}]', "inconnus"),
        ('[{"ref": "a", "kind": "x", "instruction": "i", "depends_on": ["a"]}]', "elle-même"),
        ('[{"ref": "a b", "kind": "x", "instruction": "i"}]', "identifiant"),
    ],
)
def test_plan_errors(text, message):
    with pytest.raises(PlanError, match=message):
        parse_plan(text)


def test_plan_too_long(settings):
    settings.MAX_SUBTASKS = 2
    with pytest.raises(PlanError, match="trop long"):
        parse_plan('[{"kind":"a","instruction":"i"},{"kind":"a","instruction":"i"},{"kind":"a","instruction":"i"}]')


def test_review_ok():
    assert parse_review('{"verdict": "redo", "feedback": "plus court", "final": ""}')["feedback"] == "plus court"


def test_review_invalid_verdict():
    with pytest.raises(PlanError):
        parse_review('{"verdict": "maybe"}')
