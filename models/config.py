from datetime import datetime
from sqlalchemy import String, Boolean, ForeignKey, JSON, DateTime, text
from sqlalchemy.orm import Mapped, mapped_column
from models.base import Base


class UserConfig(Base):
    __tablename__ = "user_configs"

    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    cron_expression: Mapped[str] = mapped_column(String(64), nullable=False, default="0 9 * * *")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Shanghai")
    target_email: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    topic: Mapped[str | None] = mapped_column(String(512), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    preferences_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("NOW()"), onupdate=text("NOW()")
    )
