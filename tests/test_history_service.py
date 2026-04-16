from services import history as history_service
from models.user import User
from models.history import GenerationHistory


def test_read_history_empty(db_session):
    user = User(email="h@example.com", password_hash="x")
    db_session.add(user)
    db_session.commit()
    assert history_service.read_history(db_session, user.id, n=10) == []


def test_append_and_read_history(db_session):
    user = User(email="h2@example.com", password_hash="x")
    db_session.add(user)
    db_session.commit()
    history_service.append_history(
        db_session, user.id,
        topic="t", title="title", angle="a", summary="s",
        tags=["x"], image_paths=["p.png"], status="success"
    )
    records = history_service.read_history(db_session, user.id, n=10)
    assert len(records) == 1
    assert records[0]["topic"] == "t"
    assert records[0]["status"] == "success"
