from fastapi import APIRouter, Depends, Response, Request, status, HTTPException
from sqlalchemy.orm import Session

from schemas.auth import RegisterRequest, LoginRequest
from models.user import User
from models.conversation import Conversation
from models.config import UserConfig
from services.db import get_db
from services.auth import (
    hash_password,
    verify_password,
    create_session,
    delete_session,
    set_session_cookie,
    clear_session_cookie,
)

router = APIRouter(prefix="/auth", tags=["auth"])

DEFAULT_PREFERENCES = {
    "style": "干货型",
    "emoji_usage": "克制，每段最多1个",
    "tag_count": "5-8个",
    "tone": "理性种草，不过度煽情",
    "format": "分段清晰，多用 emoji 列表",
    "avoid": ["夸张标题党", "过度滤镜描述"],
}


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(req: RegisterRequest, response: Response, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == req.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="该邮箱已被注册")

    user = User(email=req.email, password_hash=hash_password(req.password))
    db.add(user)
    db.flush()

    db.add(Conversation(user_id=user.id))
    db.add(UserConfig(
        user_id=user.id,
        cron_expression="0 9 * * *",
        timezone="Asia/Shanghai",
        target_email=req.email,
        preferences_json=DEFAULT_PREFERENCES,
    ))
    db.commit()

    session_id = create_session(db, user.id)
    set_session_cookie(response, session_id)
    return {"id": user.id, "email": user.email}


@router.post("/login")
def login(req: LoginRequest, response: Response, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=400, detail="邮箱或密码错误")

    session_id = create_session(db, user.id)
    set_session_cookie(response, session_id)
    return {"id": user.id, "email": user.email}


@router.post("/logout")
def logout(response: Response, request: Request, db: Session = Depends(get_db)):
    session_id = request.cookies.get("session_id")
    if session_id:
        delete_session(db, session_id)
    clear_session_cookie(response)
    return {"ok": True}
