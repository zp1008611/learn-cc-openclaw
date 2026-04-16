import logging
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from schemas.config import UserConfigOut, UserConfigUpdateRequest
from models.config import UserConfig
from models.user import User
from services.db import get_db
from services.auth import get_current_user
from services.scheduler import reschedule_user_job

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/config")
def get_config(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    config = db.query(UserConfig).filter(UserConfig.user_id == user.id).first()
    if not config:
        raise HTTPException(status_code=404, detail="Config not found")
    return UserConfigOut(
        email=user.email,
        cron_expression=config.cron_expression,
        timezone=config.timezone,
        target_email=config.target_email,
        topic=config.topic,
        enabled=config.enabled,
        preferences_json=config.preferences_json or {},
    )


@router.put("/config")
def update_config(
    req: UserConfigUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    config = db.query(UserConfig).filter(UserConfig.user_id == user.id).first()
    if not config:
        raise HTTPException(status_code=404, detail="Config not found")

    updates = req.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(config, k, v)

    db.commit()

    # 若 cron/timezone 变化则 reschedule
    if "cron_expression" in updates or "timezone" in updates:
        reschedule_user_job(user.id, config.cron_expression, config.timezone)

    return UserConfigOut(
        email=user.email,
        cron_expression=config.cron_expression,
        timezone=config.timezone,
        target_email=config.target_email,
        topic=config.topic,
        enabled=config.enabled,
        preferences_json=config.preferences_json or {},
    )
