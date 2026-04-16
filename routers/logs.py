import logging
from pathlib import Path

from fastapi import APIRouter, Query, Depends

from models.user import User
from services.auth import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter()

PROJECT_ROOT = Path(__file__).parent.parent
DEFAULT_LOG_PATH = PROJECT_ROOT / "logs" / "agent.log"


@router.get("/logs")
async def get_logs(
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
):
    if not DEFAULT_LOG_PATH.exists():
        return {"lines": [], "total": 0}

    lines = DEFAULT_LOG_PATH.read_text(encoding="utf-8").splitlines()
    total = len(lines)
    sliced = lines[-(offset + limit) : len(lines) - offset or None]
    if offset > 0:
        sliced = lines[-(offset + limit) : -offset or None]
    else:
        sliced = lines[-limit:]

    return {"lines": sliced, "total": total}
