from unittest.mock import patch
import services.scheduler as sched


def test_reschedule_user_job(tmp_path):
    sched.init_scheduler(tmp_path)
    sched.reschedule_user_job("user-1", "0 8 * * *", "Asia/Shanghai")
    job = sched._scheduler.get_job("gen_user-1")
    assert job is not None
    sched.stop_scheduler()


def test_generate_for_user_skips_when_disabled(db_session):
    from models.user import User
    from models.config import UserConfig
    user = User(email="s@example.com", password_hash="x")
    db_session.add(user)
    db_session.flush()
    cfg = UserConfig(user_id=user.id, enabled=False, cron_expression="0 9 * * *", timezone="Asia/Shanghai", target_email="s@example.com")
    db_session.add(cfg)
    db_session.commit()

    with patch("core.agent.agent_loop_blocking") as mock_agent:
        sched.generate_for_user(user.id)
        mock_agent.assert_not_called()
