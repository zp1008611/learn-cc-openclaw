from unittest.mock import patch, MagicMock
from pathlib import Path
from services.email_sender import send_email, EmailError


def test_send_email_calls_resend(tmp_path):
    img = tmp_path / "page_001.png"
    img.write_bytes(b"PNG")

    with patch("services.email_sender.resend.Emails.send") as mock_send:
        mock_send.return_value = {"id": "fake-id"}
        result = send_email(
            to="user@example.com",
            from_addr="agent@domain.com",
            subject="今日小红书图文",
            body="<p>今日内容</p>",
            attachments=[img],
        )
    assert result == "fake-id"
    mock_send.assert_called_once()


def test_send_email_raises_on_api_error():
    with patch("services.email_sender.resend.Emails.send", side_effect=Exception("API down")):
        try:
            send_email(
                to="user@example.com",
                from_addr="agent@domain.com",
                subject="测试",
                body="<p>测试</p>",
                attachments=[],
            )
            assert False, "应当抛出 EmailError"
        except EmailError as e:
            assert "API down" in str(e)
