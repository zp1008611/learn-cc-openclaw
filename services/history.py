from typing import List
from sqlalchemy.orm import Session
from models.history import GenerationHistory


def read_history(db: Session, user_id: str, n: int = 30) -> List[dict]:
    records = (
        db.query(GenerationHistory)
        .filter(GenerationHistory.user_id == user_id)
        .order_by(GenerationHistory.created_at.desc())
        .limit(n)
        .all()
    )
    return [
        {
            "id": r.id,
            "topic": r.topic,
            "title": r.title,
            "angle": r.angle,
            "summary": r.summary,
            "tags": r.tags or [],
            "image_paths": r.image_paths or [],
            "status": r.status,
            "error_msg": r.error_msg,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in records
    ]


def append_history(
    db: Session,
    user_id: str,
    topic: str | None,
    title: str | None,
    angle: str | None,
    summary: str | None,
    tags: List[str] | None,
    image_paths: List[str] | None,
    status: str,
    error_msg: str | None = None,
) -> None:
    db.add(GenerationHistory(
        user_id=user_id,
        topic=topic,
        title=title,
        angle=angle,
        summary=summary,
        tags=tags,
        image_paths=image_paths,
        status=status,
        error_msg=error_msg,
    ))
    db.commit()
