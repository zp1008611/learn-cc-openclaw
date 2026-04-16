import json
import logging
from pathlib import Path

from fastapi import APIRouter, Depends, Request, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from core.agent import agent_loop_streaming
from models.history import ChatMessage
from models.conversation import Conversation
from models.user import User
from services.db import get_db
from services.auth import get_current_user
from schemas.chat import ChatRequest, ChatHistoryResponse, ChatMessageOut

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/chat/messages")
def get_messages(
    limit: int = 50,
    before: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    limit = min(max(limit, 1), 100)
    conversation = db.query(Conversation).filter(Conversation.user_id == user.id).first()
    if not conversation:
        return ChatHistoryResponse(messages=[], has_more=False)

    query = (
        db.query(ChatMessage)
        .filter(ChatMessage.user_id == user.id, ChatMessage.conversation_id == conversation.id)
    )
    if before:
        before_msg = db.query(ChatMessage).filter(ChatMessage.id == before).first()
        if before_msg:
            query = query.filter(ChatMessage.created_at < before_msg.created_at)

    rows = query.order_by(ChatMessage.created_at.desc()).limit(limit + 1).all()
    has_more = len(rows) > limit
    rows = rows[:limit]

    messages = [
        ChatMessageOut(
            id=r.id,
            role=r.role,
            content=r.content,
            metadata=r.metadata_,
            created_at=r.created_at.isoformat(),
        )
        for r in reversed(rows)
    ]
    return ChatHistoryResponse(messages=messages, has_more=has_more)


@router.post("/chat/clear")
def clear_chat(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    conversation = db.query(Conversation).filter(Conversation.user_id == user.id).first()
    if conversation:
        db.query(ChatMessage).filter(
            ChatMessage.user_id == user.id,
            ChatMessage.conversation_id == conversation.id,
        ).delete()
        db.commit()
    return {"ok": True}


@router.post("/chat/stream")
async def chat_stream(
    req: ChatRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    conversation = db.query(Conversation).filter(Conversation.user_id == user.id).first()
    if not conversation:
        raise HTTPException(status_code=500, detail="Conversation not found")

    async def event_generator():
        yield f'data: {json.dumps({"type": "status", "message": "正在思考..."}, ensure_ascii=False)}\n\n'
        try:
            async for chunk in agent_loop_streaming(
                user_id=user.id,
                conversation_id=conversation.id,
                new_message=req.message,
                project_root=Path(__file__).parent.parent,
            ):
                yield chunk
        except Exception as e:
            logger.error(f"agent_loop error: {e}", exc_info=True)
            msg = str(e)
            if msg.strip().startswith("<"):
                msg = "LLM 服务返回错误（请检查 API Key 和网络配置）"
            elif len(msg) > 500:
                msg = msg[:500] + "...[truncated]"
            yield f'data: {json.dumps({"type": "error", "message": msg}, ensure_ascii=False)}\n\n'

    return StreamingResponse(event_generator(), media_type="text/event-stream")
