"""Sign in with Google - OAuth flow tested offline with a fake Google token endpoint."""
import base64
import json
import time
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.system

CLIENT_ID = "test-client.apps.googleusercontent.com"


def make_id_token(**claims):
    base = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": "1234567890",
            "email": "neha@gmail.example", "email_verified": True, "name": "Neha Google", "exp": time.time() + 3600}
    base.update(claims)
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{enc({'alg': 'RS256'})}.{enc(base)}.signature"


@pytest.fixture
def google(app_instance, monkeypatch):
    monkeypatch.setenv("AIML66_GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("AIML66_GOOGLE_CLIENT_SECRET", "test-secret-value")
    monkeypatch.setenv("AIML66_GOOGLE_REDIRECT_URI", "http://localhost:8000/api/auth/google/callback")
    calls = []
    fake = {"id_token": make_id_token()}

    def http_post(url, data):
        calls.append((url, data))
        return fake

    app_instance.state.runtime.google.http_post = http_post
    c = TestClient(app_instance, follow_redirects=False)
    c.calls, c.fake = calls, fake
    return c


def start(c, next_path="/app"):
    r = c.get("/api/auth/google/start", params={"next": next_path})
    assert r.status_code == 303
    url = urlparse(r.headers["location"])
    return url, parse_qs(url.query)


def test_disabled_without_configuration(anon, monkeypatch):
    monkeypatch.delenv("AIML66_GOOGLE_CLIENT_ID", raising=False)
    assert anon.get("/api/auth/google/status").json()["enabled"] is False
    r = anon.get("/api/auth/google/start", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/signin?error=google_not_configured"


def test_start_redirects_to_google_with_state_and_pkce(google):
    assert google.get("/api/auth/google/status").json()["enabled"] is True
    url, q = start(google)
    assert url.netloc == "accounts.google.com"
    assert q["client_id"] == [CLIENT_ID] and q["response_type"] == ["code"]
    assert q["scope"] == ["openid email profile"] and q["code_challenge_method"] == ["S256"]
    assert len(q["state"][0]) > 20 and len(q["code_challenge"][0]) > 20
    assert "test-secret-value" not in url.geturl()


def test_callback_creates_account_and_signs_in(google, app_instance):
    _, q = start(google, "/app#/expert")
    r = google.get("/api/auth/google/callback", params={"code": "auth-code", "state": q["state"][0]})
    assert r.status_code == 303 and r.headers["location"] == "/app#/expert"
    me = google.get("/api/auth/me").json()["user"]
    assert me["email"] == "neha@gmail.example" and me["role"] == "client" and me["full_name"] == "Neha Google"
    url, data = google.calls[0]
    assert url == "https://oauth2.googleapis.com/token"
    assert data["code"] == "auth-code" and data["grant_type"] == "authorization_code" and data["code_verifier"]
    row = app_instance.state.runtime.db.query_one("SELECT google_sub FROM users WHERE email='neha@gmail.example'")
    assert row["google_sub"] == "1234567890"


def test_state_is_single_use(google):
    _, q = start(google)
    assert google.get("/api/auth/google/callback", params={"code": "c", "state": q["state"][0]}).status_code == 303
    google.post("/api/auth/logout")
    r = google.get("/api/auth/google/callback", params={"code": "c", "state": q["state"][0]})
    assert r.headers["location"] == "/signin?error=invalid_state"
    assert google.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize("claims,code", [
    ({"aud": "someone-else.apps.googleusercontent.com"}, "bad_token"),
    ({"iss": "https://evil.example"}, "bad_token"),
    ({"exp": time.time() - 10}, "bad_token"),
    ({"email_verified": False}, "email_not_verified"),
])
def test_invalid_tokens_are_rejected(google, claims, code):
    google.fake["id_token"] = make_id_token(**claims)
    _, q = start(google)
    r = google.get("/api/auth/google/callback", params={"code": "c", "state": q["state"][0]})
    assert r.headers["location"] == f"/signin?error={code}"
    assert google.get("/api/auth/me").status_code == 401


def test_forged_state_and_cancel_are_rejected(google):
    assert google.get("/api/auth/google/callback", params={"code": "c", "state": "forged"}).headers["location"] == "/signin?error=invalid_state"
    assert google.get("/api/auth/google/callback", params={"error": "access_denied"}).headers["location"] == "/signin?error=google_cancelled"
    assert not google.calls  # Google's token endpoint was never called


def test_existing_email_account_is_linked_not_duplicated(google, app_instance):
    auth = app_instance.state.runtime.auth
    existing = auth.register(email="neha@gmail.example", password="Password123", full_name="Neha Existing")
    _, q = start(google)
    google.get("/api/auth/google/callback", params={"code": "c", "state": q["state"][0]})
    me = google.get("/api/auth/me").json()["user"]
    assert me["user_id"] == existing["user_id"] and me["full_name"] == "Neha Existing"
    assert app_instance.state.runtime.db.scalar("SELECT COUNT(*) FROM users WHERE email='neha@gmail.example'") == 1


def test_open_redirect_is_prevented(google):
    _, q = start(google, "//evil.example/steal")
    r = google.get("/api/auth/google/callback", params={"code": "c", "state": q["state"][0]})
    assert r.headers["location"] == "/app"


def test_google_only_account_cannot_sign_in_with_a_password(google):
    _, q = start(google)
    google.get("/api/auth/google/callback", params={"code": "c", "state": q["state"][0]})
    google.post("/api/auth/logout")
    r = google.post("/api/auth/login", json={"email": "neha@gmail.example", "password": "anything123"})
    assert r.status_code == 401
