from unittest.mock import patch


def _make_client_with_user(client):
    client.post("/auth/register", json={"email": "chat@example.com", "password": "12345678"})
    return client


def test_get_messages_requires_auth(client):
    res = client.get("/chat/messages")
    assert res.status_code == 401


def test_chat_stream_requires_auth(client):
    res = client.post("/chat/stream", json={"message": "hi"})
    assert res.status_code == 401


def test_get_messages_empty(client):
    c = _make_client_with_user(client)
    res = c.get("/chat/messages")
    assert res.status_code == 200
    data = res.json()
    assert data["messages"] == []
    assert data["has_more"] is False


def test_clear_chat(client):
    c = _make_client_with_user(client)
    res = c.post("/chat/clear")
    assert res.status_code == 200


def test_chat_stream_sse(client):
    c = _make_client_with_user(client)

    async def fake_stream(user_id, conversation_id, new_message, project_root):
        yield 'data: {"type":"text","delta":"你好"}\n\n'
        yield 'data: {"type":"done"}\n\n'

    with patch("routers.chat.agent_loop_streaming", fake_stream):
        res = c.post("/chat/stream", json={"message": "hello"})
    assert res.status_code == 200
    assert "text/event-stream" in res.headers["content-type"]
    assert "你好" in res.text
