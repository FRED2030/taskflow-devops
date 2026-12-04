from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_ready():
    r = client.get("/ready")
    assert r.status_code == 200
    assert r.json()["status"] == "ready"


def test_task_crud():
    r = client.post("/api/tasks", json={"title": "Write Terraform"})
    assert r.status_code == 201
    task = r.json()
    assert task["title"] == "Write Terraform"
    assert task["done"] is False

    r = client.get(f"/api/tasks/{task['id']}")
    assert r.status_code == 200

    r = client.put(f"/api/tasks/{task['id']}", json={"title": "Write Terraform", "done": True})
    assert r.status_code == 200
    assert r.json()["done"] is True

    assert any(t["id"] == task["id"] for t in client.get("/api/tasks").json())

    assert client.delete(f"/api/tasks/{task['id']}").status_code == 204
    assert client.get(f"/api/tasks/{task['id']}").status_code == 404


def test_validation():
    assert client.post("/api/tasks", json={"title": ""}).status_code == 422


def test_missing_task():
    assert client.delete("/api/tasks/does-not-exist").status_code == 404


def test_metrics_exposed():
    client.get("/health")
    r = client.get("/metrics")
    assert r.status_code == 200
    assert "http_requests_total" in r.text
