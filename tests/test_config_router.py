def _make_client_with_user(client):
    client.post("/auth/register", json={"email": "cfg@example.com", "password": "12345678"})
    return client


def test_get_config_requires_auth(client):
    res = client.get("/config")
    assert res.status_code == 401


def test_get_config(client):
    c = _make_client_with_user(client)
    res = c.get("/config")
    assert res.status_code == 200
    data = res.json()
    assert data["email"] == "cfg@example.com"
    assert data["cron_expression"] == "0 9 * * *"


def test_update_config(client):
    c = _make_client_with_user(client)
    res = c.put("/config", json={"target_email": "new@example.com", "enabled": False})
    assert res.status_code == 200
    assert res.json()["target_email"] == "new@example.com"
    assert res.json()["enabled"] is False


def test_invalid_cron_rejected(client):
    c = _make_client_with_user(client)
    res = c.put("/config", json={"cron_expression": "invalid"})
    assert res.status_code == 422
