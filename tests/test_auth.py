import pytest


def test_register_and_login(client):
    res = client.post("/auth/register", json={"email": "test@example.com", "password": "12345678"})
    assert res.status_code == 201
    data = res.json()
    assert data["email"] == "test@example.com"
    assert "session_id" in [c.name for c in res.cookies.jar]

    res2 = client.post("/auth/login", json={"email": "test@example.com", "password": "12345678"})
    assert res2.status_code == 200


def test_register_duplicate_email(client):
    client.post("/auth/register", json={"email": "dup@example.com", "password": "12345678"})
    res = client.post("/auth/register", json={"email": "dup@example.com", "password": "12345678"})
    assert res.status_code == 400
    assert "已被注册" in res.json()["detail"]


def test_login_wrong_password(client):
    client.post("/auth/register", json={"email": "wrong@example.com", "password": "12345678"})
    res = client.post("/auth/login", json={"email": "wrong@example.com", "password": "badpass"})
    assert res.status_code == 400
    assert "邮箱或密码错误" in res.json()["detail"]


def test_logout_clears_cookie(client):
    client.post("/auth/register", json={"email": "logout@example.com", "password": "12345678"})
    res = client.post("/auth/logout")
    assert res.status_code == 200
    cookie = res.cookies.get("session_id")
    assert cookie is None or cookie == ""
