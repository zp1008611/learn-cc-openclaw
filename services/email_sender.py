import base64
import os
from pathlib import Path

import resend

resend.api_key = os.environ.get("RESEND_API_KEY", "")


class EmailError(Exception):
    pass


def send_email(
    to: str,
    from_addr: str,
    subject: str,
    body: str,
    attachments: list[Path],
) -> str:
    """发送邮件，返回 Resend message ID。"""
    encoded_attachments = []
    for path in attachments:
        content = base64.b64encode(path.read_bytes()).decode()
        encoded_attachments.append({
            "filename": path.name,
            "content": content,
        })

    params = {
        "from": from_addr,
        "to": [to],
        "subject": subject,
        "html": body,
    }
    if encoded_attachments:
        params["attachments"] = encoded_attachments

    try:
        response = resend.Emails.send(params)
        return response["id"]
    except Exception as e:
        raise EmailError(f"邮件发送失败: {e}") from e
