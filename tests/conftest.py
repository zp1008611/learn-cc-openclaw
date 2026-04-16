import os
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

os.environ.setdefault("DATABASE_URL", "postgresql://user:pass@localhost/xiaohongshu_agent_test")
os.environ.setdefault("SESSION_SECRET", "test-secret")
os.environ.setdefault("FROM_EMAIL", "test@example.com")

from models.base import Base
from services.db import get_db

# Ensure all models are registered in Base.metadata
import models.user
import models.config
import models.history
import models.conversation
import models.session

TEST_DB_URL = os.environ["DATABASE_URL"]
engine = create_engine(TEST_DB_URL, pool_pre_ping=True)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def pytest_sessionstart(session):
    Base.metadata.create_all(bind=engine)


def pytest_sessionfinish(session, exitstatus):
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db_session():
    connection = engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)
    yield session
    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def client(db_session):
    from main import app
    from services import auth
    def override_get_db():
        yield db_session
    app.dependency_overrides[get_db] = override_get_db
    # Make session cookies non-secure so TestClient over http sends them
    original_set_cookie = auth.set_session_cookie
    def _insecure_set_cookie(response, session_id):
        response.set_cookie(
            key=auth.SESSION_COOKIE_NAME,
            value=session_id,
            httponly=True,
            secure=False,
            samesite="Lax",
            max_age=auth.SESSION_DAYS * 86400,
        )
    auth.set_session_cookie = _insecure_set_cookie
    # routers.auth imports set_session_cookie directly, so patch there too
    import routers.auth as _rauth
    _rauth.set_session_cookie = _insecure_set_cookie
    yield TestClient(app)
    auth.set_session_cookie = original_set_cookie
    _rauth.set_session_cookie = original_set_cookie
    app.dependency_overrides.clear()
