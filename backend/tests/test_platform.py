"""Platform: accounts, sessions, roles, public pages and 'talk to an expert' requests."""
import pytest
from fastapi.testclient import TestClient

from conftest import PUBLISH_TASK

pytestmark = pytest.mark.system

CLIENT = {"full_name": "Priya Test", "email": "Priya@Client.example", "password": "Client1234", "organisation": "Test Org"}
REQUEST = {"name": "Meera Test", "email": "meera@org.example", "service": "human-approval", "preferred_contact": "email",
           "message": "We need human approval before agents publish anything.", "consent": True}


def test_public_pages_and_endpoints_need_no_login(anon):
    for path in ("/", "/signin", "/signup", "/app", "/site.js", "/app.js"):
        assert anon.get(path).status_code == 200, path
    assert "Talk to an expert" in anon.get("/").text
    assert anon.get("/api/health").json()["status"] == "ok"
    assert len(anon.get("/api/public/services").json()) >= 6
    assert "runs" in anon.get("/api/public/summary").json()
    assert anon.get("/api/auth/session").json() == {"user": None}


def test_platform_api_requires_sign_in(anon):
    for path in ("/api/tasks", "/api/runs", "/api/approvals", "/api/metrics", "/api/settings", "/api/consultations"):
        assert anon.get(path).status_code == 401, path
    assert anon.post("/api/tasks", json={"text": "Research audit logging for agents."}).status_code == 401


def test_register_login_me_logout(anon, app_instance):
    r = anon.post("/api/auth/register", json=CLIENT)
    assert r.status_code == 201 and r.json()["user"]["role"] == "client"
    assert r.json()["user"]["email"] == "priya@client.example"
    assert "password_hash" not in r.json()["user"]
    assert anon.get("/api/auth/me").json()["user"]["full_name"] == "Priya Test"
    assert anon.get("/api/tasks").status_code == 200
    anon.post("/api/auth/logout")
    assert anon.get("/api/auth/me").status_code == 401
    assert anon.post("/api/auth/login", json={"email": "priya@client.example", "password": "wrong-pass1"}).status_code == 401
    assert anon.post("/api/auth/login", json={"email": "PRIYA@client.example", "password": "Client1234"}).status_code == 200
    row = app_instance.state.runtime.db.query_one("SELECT password_hash FROM users WHERE email='priya@client.example'")
    assert "Client1234" not in row["password_hash"] and len(row["password_hash"]) == 64


@pytest.mark.parametrize("bad", [
    {"password": "short1"}, {"password": "lettersonly"}, {"email": "not-an-email"}, {"full_name": "X"},
])
def test_registration_validation(anon, bad):
    assert anon.post("/api/auth/register", json={**CLIENT, **bad}).status_code == 422


def test_duplicate_registration_and_no_self_promotion(anon):
    assert anon.post("/api/auth/register", json=CLIENT).status_code == 201
    assert anon.post("/api/auth/register", json=CLIENT).status_code == 409
    assert anon.post("/api/auth/register", json={**CLIENT, "email": "x@y.example", "role": "admin"}).status_code == 422


def test_sign_in_is_throttled_after_repeated_failures(anon):
    anon.post("/api/auth/register", json=CLIENT)
    anon.post("/api/auth/logout")
    codes = [anon.post("/api/auth/login", json={"email": CLIENT["email"], "password": "Wrong12345"}).status_code for _ in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429


def test_role_restrictions(app_instance):
    with TestClient(app_instance) as c:
        c.post("/api/auth/register", json=CLIENT)
        assert c.post("/api/demo/seed").status_code == 403
        assert c.post("/api/evaluations/run", json={"repetitions": 1}).status_code == 403
        assert c.get("/api/users").status_code == 403
        settings = c.get("/api/settings").json()["settings"]
        assert c.put("/api/settings", json={"settings": settings}).status_code == 403


def test_approval_decision_is_recorded_under_signed_in_user(client):
    task = client.post("/api/tasks", json={"text": PUBLISH_TASK, "run_immediately": True}).json()
    assert task["created_by"]
    apr = client.get("/api/approvals", params={"status": "PENDING"}).json()[0]
    decided = client.post(f"/api/approvals/{apr['approval_id']}/approve", json={"actor": "someone-else", "reason": "ok"}).json()
    assert decided["decided_by"] == "Test Admin"


def test_talk_to_an_expert_public_request_and_expert_workflow(anon, client, app_instance):
    created = anon.post("/api/consultations", json=REQUEST)
    assert created.status_code == 201 and created.json()["reference"].startswith("REQ-")
    assert anon.post("/api/consultations", json={**REQUEST, "consent": False}).status_code == 422
    assert anon.post("/api/consultations", json={**REQUEST, "service": "unknown"}).status_code == 422
    assert anon.post("/api/consultations", json={**REQUEST, "website": "spam.example"}).status_code == 400

    queue = client.get("/api/consultations").json()
    assert len(queue) == 1 and queue[0]["status"] == "NEW"
    cid = queue[0]["consultation_id"]
    upd = client.patch(f"/api/consultations/{cid}", json={"assign_to_me": True, "status": "CONTACTED", "note": "Called, left message"}).json()
    assert upd["assigned_to"] == "Test Admin" and upd["status"] == "CONTACTED" and len(upd["notes"]) == 3
    assert any(n["kind"] == "CONSULTATION_REQUESTED" for n in client.get("/api/notifications").json())


def test_clients_see_only_their_own_requests_and_cannot_update(app_instance, anon):
    anon.post("/api/consultations", json=REQUEST)  # someone else's request
    with TestClient(app_instance) as c:
        c.post("/api/auth/register", json=CLIENT)
        c.post("/api/consultations", json={**REQUEST, "name": "Priya Test", "email": "priya@client.example"})
        mine = c.get("/api/consultations").json()
        assert len(mine) == 1 and mine[0]["email"] == "priya@client.example"
        assert c.patch(f"/api/consultations/{mine[0]['consultation_id']}", json={"status": "CLOSED"}).status_code == 403
        assert not any(n["kind"] == "CONSULTATION_REQUESTED" for n in c.get("/api/notifications").json())


def test_public_request_rate_limit(anon):
    codes = [anon.post("/api/consultations", json=REQUEST).status_code for _ in range(6)]
    assert codes[:5] == [201] * 5 and codes[5] == 429


def test_admin_user_management(client):
    client.post("/api/auth/logout")
    client.post("/api/auth/register", json=CLIENT)
    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"email": "admin@test.example", "password": "Admin12345"})
    users = client.get("/api/users").json()
    target = next(u for u in users if u["email"] == "priya@client.example")
    assert client.put(f"/api/users/{target['user_id']}/role", json={"role": "expert"}).json()["role"] == "expert"
    me = client.get("/api/auth/me").json()["user"]
    assert client.put(f"/api/users/{me['user_id']}/role", json={"role": "client"}).status_code == 400


def test_demo_accounts_seeded_and_listed_locally(client):
    seeded = client.post("/api/demo/seed").json()
    roles = {a["role"] for a in seeded["accounts"]}
    assert roles == {"admin", "expert", "client"} and seeded["consultations_created"] >= 6
    accounts = client.get("/api/auth/demo-accounts").json()
    assert {a["role"] for a in accounts} == {"admin", "expert", "client"}
    assert len(client.get("/api/consultations").json()) >= 6


def test_public_deploy_seeds_on_start_and_locks_admin(tmp_path, monkeypatch):
    """Render-style start: empty database is seeded once; the admin uses the secret, not the published password."""
    from app.demo.seed import DEMO_USERS
    from app.main import create_app
    from app.orchestration.services import SyncDispatcher

    monkeypatch.setenv("AIML66_SEED_ON_START", "1")
    monkeypatch.setenv("AIML66_ADMIN_PASSWORD", "Deploy-Secret-2026")
    app = create_app(tmp_path / "deploy.db", dispatcher=SyncDispatcher(), pacing=False, sweeper=False)
    db = app.state.runtime.db
    seeded_tasks = db.scalar("SELECT COUNT(*) FROM tasks WHERE is_demo=1")
    assert db.scalar("SELECT COUNT(*) FROM users WHERE is_demo=1") == len(DEMO_USERS)
    assert seeded_tasks > 0

    admin = next(u for u in DEMO_USERS if u["role"] == "admin")
    client_user = next(u for u in DEMO_USERS if u["role"] == "client")
    with TestClient(app) as c:
        assert c.post("/api/auth/login", json={"email": admin["email"], "password": admin["password"]}).status_code == 401
        assert c.post("/api/auth/login", json={"email": admin["email"], "password": "Deploy-Secret-2026"}).status_code == 200
        assert c.post("/api/auth/login", json={"email": client_user["email"], "password": client_user["password"]}).status_code == 200
        assert all(a["role"] != "admin" for a in c.get("/api/auth/demo-accounts").json())

    # a restart on the same database does not seed twice
    again = create_app(tmp_path / "deploy.db", dispatcher=SyncDispatcher(), pacing=False, sweeper=False)
    assert again.state.runtime.db.scalar("SELECT COUNT(*) FROM tasks WHERE is_demo=1") == seeded_tasks
