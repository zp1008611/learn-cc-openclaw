from pydantic import BaseModel, Field
from typing import Literal


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)


class ChatMessageOut(BaseModel):
    id: str
    role: Literal["system", "user", "assistant", "tool"]
    content: str | None
    metadata: dict | None
    created_at: str


class ChatHistoryResponse(BaseModel):
    messages: list[ChatMessageOut]
    has_more: bool
