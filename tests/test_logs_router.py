import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    from routers import logs
    monkeypatch.setattr(logs, "DEFAULT_LOG_PATH", tmp_path / "agent.log")
    from main import app
    return TestClient(app)


def test_get_logs_empty(client):
    response = client.get("/logs")
    assert response.status_code == 200
    data = response.json()
    assert data["lines"] == []
    assert data["total"] == 0


def test_get_logs_returns_lines(client):
    from routers import logs
    logs.DEFAULT_LOG_PATH.write_text("line1\nline2\nline3\n")
    response = client.get("/logs")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 3
    assert data["lines"] == ["line1", "line2", "line3"]


def test_get_logs_limit(client):
    from routers import logs
    logs.DEFAULT_LOG_PATH.write_text("a\nb\nc\nd\n")
    response = client.get("/logs?limit=2")
    data = response.json()
    assert data["lines"] == ["c", "d"]
    assert data["total"] == 4


def test_get_logs_offset(client):
    from routers import logs
    logs.DEFAULT_LOG_PATH.write_text("a\nb\nc\nd\n")
    response = client.get("/logs?limit=2&offset=1")
    data = response.json()
    assert data["lines"] == ["b", "c"]
    assert data["total"] == 4


def test_get_logs_validation(client):
    response = client.get("/logs?limit=0")
    assert response.status_code == 422
    response = client.get("/logs?offset=-1")
    assert response.status_code == 422
