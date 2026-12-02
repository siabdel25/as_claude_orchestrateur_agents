"""P2 — Authentification : connexion obligatoire, session + CSRF, jeton, missions privées, configuration réservée aux admins."""
from io import StringIO

import pytest
from django.core.management import call_command
from django.test import Client as DjangoClient
from rest_framework.test import APIClient

from orchestrator import artifacts
from orchestrator.models import AIModel, CallLog, Mission

PASSWORD = "motdepasse-alice-123"


@pytest.fixture
def alice(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.mark.parametrize("url", ["/api/missions/", "/api/dashboard/", "/api/models/", "/api/calls/", "/api/stats/",
                                 "/api/routing/", "/api/domains/", "/api/agents/", "/api/clients/"])
def test_anonymous_is_refused(db, url):
    assert APIClient().get(url).status_code in (401, 403)


def test_me_anonymous_and_csrf_cookie(db):
    r = APIClient().get("/api/auth/me/")
    assert r.json() == {"authenticated": False} and "csrftoken" in r.cookies


def test_session_login_requires_csrf_then_works(user):
    c = DjangoClient(enforce_csrf_checks=True)
    assert c.post("/api/auth/login/", {"username": "alice", "password": PASSWORD},
                  content_type="application/json").status_code == 403  # sans jeton CSRF
    token = c.get("/api/auth/csrf/").cookies["csrftoken"].value
    bad = c.post("/api/auth/login/", {"username": "alice", "password": "faux"}, content_type="application/json",
                 HTTP_X_CSRFTOKEN=token)
    assert bad.status_code == 400 and "incorrect" in bad.json()["detail"]
    ok = c.post("/api/auth/login/", {"username": "alice", "password": PASSWORD}, content_type="application/json",
                HTTP_X_CSRFTOKEN=token)
    assert ok.json() == {"authenticated": True, "username": "alice", "is_admin": False}
    assert c.get("/api/missions/").status_code == 200
    token = c.cookies["csrftoken"].value  # renouvelé à la connexion
    assert c.post("/api/missions/", {"prompt": "x"}, content_type="application/json").status_code == 403  # CSRF exigé
    assert c.post("/api/auth/logout/", {}, content_type="application/json", HTTP_X_CSRFTOKEN=token).status_code == 200
    assert c.get("/api/missions/").status_code == 403


def test_login_attempts_are_throttled(user, mocker):
    from django.core.cache import cache
    from rest_framework.throttling import ScopedRateThrottle

    cache.clear()
    mocker.patch.object(ScopedRateThrottle, "THROTTLE_RATES", {"login": "2/min"})
    c = APIClient()
    codes = [c.post("/api/auth/login/", {"username": "alice", "password": "faux"}, format="json").status_code
             for _ in range(3)]
    assert codes == [400, 400, 429]
    cache.clear()


def test_api_token(user):
    c = APIClient()
    c.force_authenticate(user)
    key = c.post("/api/auth/token/").json()["token"]
    assert c.post("/api/auth/token/").json()["token"] == key  # stable
    t = APIClient()
    t.credentials(HTTP_AUTHORIZATION=f"Token {key}")
    assert t.get("/api/missions/").status_code == 200
    assert c.delete("/api/auth/token/").status_code == 204
    assert t.get("/api/missions/").status_code in (401, 403)


def test_missions_are_private(alice, user, mission, make_subtask, baskets):
    """`mission` appartient à l'admin : alice ne la voit pas, ni ses sous-tâches, appels ou fichiers."""
    st = make_subtask()
    CallLog.objects.create(mission=mission, role="exec", model_name="x", basket="local", prompt="secret")
    (artifacts.area(mission.pk, "input") / "contrat.pdf").write_bytes(b"%PDF")
    assert alice.get("/api/missions/").json() == []
    assert alice.get(f"/api/missions/{mission.pk}/").status_code == 404
    assert alice.get(f"/api/subtasks/{st.pk}/").status_code == 404
    assert alice.get("/api/calls/").json()["count"] == 0
    assert alice.get(f"/api/missions/{mission.pk}/files/download/", {"path": "input/contrat.pdf"}).status_code == 404
    assert alice.post(f"/api/missions/{mission.pk}/run/").status_code == 404
    r = alice.post("/api/missions/", {"prompt": "la mienne"}, format="json")
    mine = Mission.objects.get(pk=r.json()["id"])
    assert mine.owner == user and [m["id"] for m in alice.get("/api/missions/").json()] == [mine.pk]
    assert alice.get("/api/dashboard/").json()["counts"] == {"draft": 1}


def test_admin_sees_all_missions(api, user, mission):
    Mission.objects.create(prompt="d'alice", owner=user)
    assert len(api.get("/api/missions/").json()) == 2


def test_configuration_is_admin_only(alice, baskets):
    assert alice.get("/api/models/").status_code == 200  # lecture : listes de l'interface
    assert alice.post("/api/models/", {"name": "x", "basket": "local"}, format="json").status_code == 403
    assert alice.patch(f"/api/models/{baskets['local'].pk}/", {"active": False}, format="json").status_code == 403
    assert alice.put("/api/routing/", {"rules": {}, "default": "local", "fallback": ["local"],
                                       "default_mission_usd": "1"}, format="json").status_code == 403
    assert alice.post("/api/agents/", {"slug": "a", "system_prompt": "p"}, format="json").status_code == 403
    assert alice.post("/api/domains/", {"slug": "d", "name": "D"}, format="json").status_code == 403
    r = alice.post("/api/clients/", {"name": "Acme"}, format="json")
    assert r.status_code == 201  # créer un client depuis le formulaire : autorisé
    assert alice.delete(f"/api/clients/{r.json()['id']}/").status_code == 403
    assert AIModel.objects.get(pk=baskets["local"].pk).active is True


def test_ensure_admin(db, monkeypatch, user):
    from django.contrib.auth import get_user_model

    orphan = Mission.objects.create(prompt="ancienne")
    out = StringIO()
    monkeypatch.delenv("HARNESS_ADMIN_USER", raising=False)
    call_command("ensure_admin", stdout=out)
    assert "HARNESS_ADMIN_USER" in out.getvalue()
    monkeypatch.setenv("HARNESS_ADMIN_USER", "chef")
    monkeypatch.setenv("HARNESS_ADMIN_PASSWORD", "court")
    call_command("ensure_admin", stdout=out)
    assert "trop court" in out.getvalue() and not get_user_model().objects.filter(is_superuser=True).exists()
    monkeypatch.setenv("HARNESS_ADMIN_PASSWORD", "un-mot-de-passe-solide")
    call_command("ensure_admin", stdout=out)
    chef = get_user_model().objects.get(username="chef")
    assert chef.is_superuser and chef.check_password("un-mot-de-passe-solide")
    orphan.refresh_from_db()
    assert orphan.owner == chef
    call_command("ensure_admin", stdout=out)  # idempotent
    assert get_user_model().objects.filter(is_superuser=True).count() == 1


def test_run_mission_owner(admin_user, user, baskets, llm):
    from .test_services import PLAN

    llm.push("claude", PLAN, PLAN)
    call_command("run_mission", "a", "--plan-only", stdout=StringIO())
    call_command("run_mission", "b", "--plan-only", "--user", "alice", stdout=StringIO())
    assert list(Mission.objects.order_by("id").values_list("owner__username", flat=True)) == ["admin", "alice"]
    with pytest.raises(Exception, match="Utilisateur inconnu"):
        call_command("run_mission", "c", "--user", "personne", stdout=StringIO())
