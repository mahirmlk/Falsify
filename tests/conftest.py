import shutil
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from falsify_api.app import create_app
from falsify_api.config import Settings
from falsify_core.engine import init_db, make_engine, make_session_factory


@pytest.fixture()
def workdir():
    # NOTE: pytest's tmp_path lives under the OS temp dir, which the execution
    # sandbox denies to child processes. Use a Python-created workspace dir.
    path = Path(f"test-work-{uuid.uuid4().hex[:8]}")
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture()
def harness(workdir):
    engine = make_engine(f"sqlite:///{(workdir / 'test.db').as_posix()}")
    init_db(engine)
    factory = make_session_factory(engine)
    settings = Settings()
    settings.embedded_worker = False
    settings.artifact_dir = str(workdir / "artifacts")
    settings.benchmark_dir = str(workdir / "no-benchmarks")
    app = create_app(session_factory=factory, settings=settings, start_embedded=False)
    with TestClient(app) as client:
        yield {"client": client, "factory": factory, "app": app, "settings": settings, "tmp": workdir}


@pytest.fixture()
def authed(harness):
    client = harness["client"]
    r = client.post("/v1/auth/signup", json={
        "email": "owner@example.com", "password": "correct-horse-9", "name": "Owner",
        "workspace_name": "Acme QA",
    })
    assert r.status_code == 200, r.text
    body = r.json()
    harness["auth"] = body
    harness["headers"] = {"Authorization": f"Bearer {body['access_token']}"}
    harness["tenant_id"] = body["tenant"]["id"]
    return harness


def drain(harness, worker_id="test-worker"):
    from falsify_worker.runner import ArtifactStore, run_until_idle

    store = ArtifactStore(harness["settings"].artifact_dir)
    return run_until_idle(harness["factory"], worker_id, store)
