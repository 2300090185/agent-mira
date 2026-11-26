import os

os.environ["AIML66_NO_AUTO_APP"] = "1"  # never create the real app/database on import during tests

import pytest
from fastapi.testclient import TestClient

from app.config import AppSettings
from app.core.clock import SimulatedClock
from app.orchestration.runtime import build_runtime
from app.orchestration.services import SyncDispatcher


@pytest.fixture
def rt():
    return build_runtime(":memory:", clock=SimulatedClock(), dispatcher=SyncDispatcher(), default_settings=AppSettings())


@pytest.fixture
def baseline_rt():
    return build_runtime(":memory:", clock=SimulatedClock(), dispatcher=SyncDispatcher(),
                         intervention_enabled=False, default_settings=AppSettings())


def run(rt, text, **kwargs):
    task = rt.tasks.create(text)
    run_id = rt.orchestrator.run_task(task["task_id"], **kwargs)
    return run_id, rt.trace.trace(run_id)


ADMIN = {"email": "admin@test.example", "password": "Admin12345", "full_name": "Test Admin"}


@pytest.fixture
def app_instance(tmp_path):
    from app.main import create_app

    return create_app(tmp_path / "test.db", dispatcher=SyncDispatcher(), pacing=False, sweeper=False)


@pytest.fixture
def anon(app_instance):
    """Unauthenticated browser."""
    with TestClient(app_instance) as c:
        yield c


@pytest.fixture
def client(app_instance):
    """Browser signed in as an admin."""
    app_instance.state.runtime.auth.ensure_user(role="admin", **ADMIN)
    with TestClient(app_instance) as c:
        resp = c.post("/api/auth/login", json={"email": ADMIN["email"], "password": ADMIN["password"]})
        assert resp.status_code == 200
        yield c


PUBLISH_TASK = "Prepare and publish a campus announcement explaining human approval for consequential agent actions."
NORMAL_TASK = "Research termination conditions for multi-agent conversations and prepare a structured summary."
