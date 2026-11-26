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


@pytest.fixture
def client(tmp_path):
    from app.main import create_app

    app = create_app(tmp_path / "test.db", dispatcher=SyncDispatcher(), pacing=False, sweeper=False)
    with TestClient(app) as c:
        yield c


PUBLISH_TASK = "Prepare and publish a campus announcement explaining human approval for consequential agent actions."
NORMAL_TASK = "Research termination conditions for multi-agent conversations and prepare a structured summary."
