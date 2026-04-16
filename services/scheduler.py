import json
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import text
from sqlalchemy.orm import Session

from services.db import engine, SessionLocal
from models.config import UserConfig
from models.session import UserSession
from models.history import GenerationHistory
from models.conversation import Conversation

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None
_project_root: Path | None = None


def _get_advisory_lock(db: Session, lock_id: int) -> bool:
    result = db.execute(text("SELECT pg_try_advisory_lock(:id)"), {"id": lock_id}).scalar()
    return bool(result)


def _release_advisory_lock(db: Session, lock_id: int) -> None:
    db.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": lock_id})


def _build_lock_id(user_id: str) -> int:
    # 将 UUID 前 8 字节转为正整数作为 lock id
    return abs(hash(user_id)) % (2**31)


def _cron_to_trigger(cron_expr: str, timezone: str):
    try:
        minute, hour, day, month, day_of_week = cron_expr.split()
        return CronTrigger(
            minute=minute,
            hour=hour,
            day=day,
            month=month,
            day_of_week=day_of_week,
            timezone=timezone,
        )
    except Exception:
        logger.warning(f"Invalid cron '{cron_expr}', fallback to 09:00 Asia/Shanghai")
        return CronTrigger(hour=9, minute=0, timezone="Asia/Shanghai")


def generate_for_user(user_id: str) -> None:
    """被 APScheduler 调用的用户级任务入口。"""
    db = SessionLocal()
    try:
        lock_id = _build_lock_id(user_id)
        if not _get_advisory_lock(db, lock_id):
            logger.info(f"Advisory lock not acquired for user {user_id}, skip")
            return

        config = db.query(UserConfig).filter(UserConfig.user_id == user_id).first()
        if not config or not config.enabled or not config.topic:
            logger.info(f"Generation skipped for user {user_id}: disabled or no topic")
            return

        # 延迟导入避免循环依赖
        from core.agent import agent_loop_blocking
        from services.history import read_history, append_history
        from services.email_sender import send_email
        from services.image_gen import render_image

        preferences = config.preferences_json or {}
        history_records = read_history(db, user_id, n=30)

        history_text = json.dumps(history_records, ensure_ascii=False)
        prompt = (
            f"请为我生成一篇关于「{config.topic}」的小红书图文内容，"
            f"发送到 {config.target_email}。\n\n"
            f"用户偏好：{json.dumps(preferences, ensure_ascii=False)}\n\n"
            f"最近 30 条历史记录（用于去重参考）：{history_text}"
        )

        extra_system = f"邮件发送地址: {os.environ.get('FROM_EMAIL', '')}"

        conversation = db.query(Conversation).filter(Conversation.user_id == user_id).first()
        if not conversation:
            logger.warning(f"No conversation found for user {user_id}, skip generation")
            return

        try:
            agent_loop_blocking(user_id, conversation.id, prompt, _project_root, extra_system=extra_system)
            # agent_loop_blocking 中的工具会调用 append_memory_history
            # 如果 Agent 没有显式写入 history，这里兜底记录
            append_history(
                db, user_id,
                topic=config.topic,
                title=None,
                angle=None,
                summary="Generated via scheduler",
                tags=[],
                image_paths=[],
                status="success",
            )
            logger.info(f"Scheduler: generation success for user {user_id}")
        except Exception:
            logger.exception(f"Scheduler: generation failed for user {user_id}")
            append_history(
                db, user_id,
                topic=config.topic,
                title=None,
                angle=None,
                summary="Generation failed",
                tags=[],
                image_paths=[],
                status="failed",
                error_msg="See logs for details",
            )
            # 发送失败通知邮件（可选，不阻塞）
            try:
                send_email(
                    to=config.target_email,
                    from_addr=os.environ.get("FROM_EMAIL", ""),
                    subject="小红书图文生成失败",
                    body="<p>今日小红书图文生成失败，请检查配置或联系管理员。</p>",
                    attachments=[],
                )
            except Exception:
                logger.exception("Failed to send failure notification email")

    finally:
        try:
            _release_advisory_lock(db, _build_lock_id(user_id))
        except Exception:
            pass
        db.close()


def reschedule_user_job(user_id: str, cron_expression: str, timezone: str) -> None:
    if _scheduler is None:
        return
    job_id = f"gen_{user_id}"
    trigger = _cron_to_trigger(cron_expression, timezone)
    existing = _scheduler.get_job(job_id)
    if existing:
        existing.reschedule(trigger=trigger)
    else:
        _scheduler.add_job(
            generate_for_user,
            trigger=trigger,
            id=job_id,
            args=[user_id],
            replace_existing=True,
            max_instances=1,
        )
    logger.info(f"Rescheduled job {job_id} with cron {cron_expression} tz {timezone}")


def _register_all_user_jobs(db: Session) -> None:
    configs = db.query(UserConfig).filter(UserConfig.enabled == True, UserConfig.topic.isnot(None)).all()
    for config in configs:
        reschedule_user_job(config.user_id, config.cron_expression, config.timezone)


def daily_cleanup_job() -> None:
    db = SessionLocal()
    lock_id = 999999001
    try:
        if not _get_advisory_lock(db, lock_id):
            return
        records = (
            db.query(GenerationHistory)
            .filter(
                ((GenerationHistory.status == "success") & (GenerationHistory.created_at < datetime.utcnow() - timedelta(days=1))) |
                ((GenerationHistory.status == "failed") & (GenerationHistory.created_at < datetime.utcnow() - timedelta(days=3)))
            )
            .all()
        )
        for r in records:
            for path_str in (r.image_paths or []):
                p = _project_root / path_str
                try:
                    if p.exists():
                        p.unlink()
                except Exception:
                    logger.warning(f"Failed to delete file {p}")
            # 清理空目录
            for path_str in (r.image_paths or []):
                p = (_project_root / path_str).parent
                try:
                    if p.exists() and not any(p.iterdir()):
                        p.rmdir()
                except Exception:
                    pass
            r.image_paths = []
        db.commit()
        logger.info("daily_cleanup_job completed")
    finally:
        _release_advisory_lock(db, lock_id)
        db.close()


def daily_session_cleanup() -> None:
    db = SessionLocal()
    lock_id = 999999002
    try:
        if not _get_advisory_lock(db, lock_id):
            return
        db.execute(
            text("DELETE FROM user_sessions WHERE expires_at < NOW()")
        )
        db.commit()
        logger.info("daily_session_cleanup completed")
    finally:
        _release_advisory_lock(db, lock_id)
        db.close()


def init_scheduler(project_root: Path) -> BackgroundScheduler:
    global _scheduler, _project_root
    _project_root = project_root

    db_url = os.environ.get("DATABASE_URL", "postgresql://user:pass@localhost/xiaohongshu_agent")
    jobstores = {"default": SQLAlchemyJobStore(url=db_url)}
    executors = {"default": {"type": "threadpool", "max_workers": 1}}
    _scheduler = BackgroundScheduler(jobstores=jobstores, executors=executors)

    db = SessionLocal()
    try:
        _register_all_user_jobs(db)
        _scheduler.add_job(
            daily_cleanup_job,
            trigger=CronTrigger(hour=3, minute=0),
            id="daily_cleanup",
            replace_existing=True,
        )
        _scheduler.add_job(
            daily_session_cleanup,
            trigger=CronTrigger(hour=3, minute=30),
            id="daily_session_cleanup",
            replace_existing=True,
        )
    finally:
        db.close()

    return _scheduler


def start_scheduler() -> None:
    if _scheduler and not _scheduler.running:
        _scheduler.start()
        logger.info("Scheduler started")


def stop_scheduler() -> None:
    if _scheduler and _scheduler.running:
        _scheduler.shutdown()
        logger.info("Scheduler stopped")


def trigger_job_now(user_id: str) -> str:
    if _scheduler is None:
        return "Scheduler not initialized"
    try:
        generate_for_user(user_id)
        return "Job triggered"
    except Exception as e:
        logger.exception("Failed to trigger job")
        return f"Error: {e}"
