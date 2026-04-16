from fastapi.testclient import TestClient


def test_root_returns_index_or_message(monkeypatch, tmp_path):
    from main import app
    client = TestClient(app)
    response = client.get("/")
    assert response.status_code in (200, 307)


def test_static_files_served(tmp_path, monkeypatch):
    from main import app
    client = TestClient(app)
    response = client.get("/static/index.html")
    assert response.status_code == 200
    assert "小红书" in response.text or "html" in response.text.lower()
