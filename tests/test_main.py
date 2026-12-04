import os

import pytest
from fastapi.testclient import TestClient

from app import store as store_mod
from app.main import app


def _postgres_available() -> bool:
    return bool(os.getenv("DB_HOST"))


@pytest.fixture(
    params=[
        "memory",
        pytest.param(
            "postgres",
            marks=pytest.mark.skipif(not _postgres_available(), reason="DB_HOST not set"),
        ),
    ]
)
def client(request):
    if request.param == "postgres":
        s = store_mod.PostgresStore(store_mod.postgres_conninfo_from_env())
    else:
        s = store_mod.MemoryStore()
    app.state.store = s
    yield TestClient(app)
    s.close()


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_ready(client):
    r = client.get("/ready")
    assert r.status_code == 200
    assert r.json()["status"] == "ready"


def test_ready_fails_when_store_down(client, monkeypatch):
    def boom():
        raise ConnectionError("db down")

    monkeypatch.setattr(app.state.store, "ping", boom)
    assert client.get("/ready").status_code == 503


def test_task_crud(client):
    r = client.post("/api/tasks", json={"title": "Write Terraform"})
    assert r.status_code == 201
    task = r.json()
    assert task["title"] == "Write Terraform"
    assert task["done"] is False

    assert client.get(f"/api/tasks/{task['id']}").status_code == 200

    r = client.put(f"/api/tasks/{task['id']}", json={"title": "Write Terraform", "done": True})
    assert r.status_code == 200
    assert r.json()["done"] is True

    assert any(t["id"] == task["id"] for t in client.get("/api/tasks").json())

    assert client.delete(f"/api/tasks/{task['id']}").status_code == 204
    assert client.get(f"/api/tasks/{task['id']}").status_code == 404


def test_validation(client):
    assert client.post("/api/tasks", json={"title": ""}).status_code == 422


def test_missing_task(client):
    assert client.delete("/api/tasks/nope").status_code == 404
    assert client.put("/api/tasks/nope", json={"title": "x"}).status_code == 404


def test_metrics_exposed(client):
    client.get("/health")
    r = client.get("/metrics")
    assert r.status_code == 200
    assert "http_requests_total" in r.text


def test_create_store_defaults_to_memory(monkeypatch):
    monkeypatch.delenv("DB_HOST", raising=False)
    assert isinstance(store_mod.create_store(), store_mod.MemoryStore)


def test_conninfo_from_env(monkeypatch):
    monkeypatch.setenv("DB_HOST", "db.example.internal")
    monkeypatch.setenv("DB_PASSWORD", "secret")
    monkeypatch.setenv("DB_SSLMODE", "require")
    info = store_mod.postgres_conninfo_from_env()
    assert "host=db.example.internal" in info
    assert "sslmode=require" in info


def test_lifespan_starts_and_stops(monkeypatch):
    monkeypatch.delenv("DB_HOST", raising=False)
    with TestClient(app) as c:
        assert c.get("/ready").status_code == 200
