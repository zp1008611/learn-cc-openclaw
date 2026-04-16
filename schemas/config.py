from pydantic import BaseModel, Field


class UserConfigOut(BaseModel):
    email: str
    cron_expression: str
    timezone: str
    target_email: str
    topic: str | None
    enabled: bool
    preferences_json: dict


class UserConfigUpdateRequest(BaseModel):
    target_email: str | None = None
    cron_expression: str | None = Field(
        default=None,
        pattern=r"^[0-9*,/-]+\s+[0-9*,/-]+\s+[0-9*,/-?LW]+\s+[0-9*,/-]+\s+[0-9*,/-?L#]+"
    )
    timezone: str | None = None
    enabled: bool | None = None
    topic: str | None = None
    preferences_json: dict | None = None
