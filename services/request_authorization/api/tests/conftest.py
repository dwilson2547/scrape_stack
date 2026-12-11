import os

# app.database builds its engine from DATABASE_URL at import time; the tests swap in their own engine
# below, but the import still needs a URL it can parse.
os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest
import app.database as db_module
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app

TEST_DB_URL = "sqlite://"  # in-memory, single shared connection

test_engine = create_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


def override_get_db():
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def setup_db(monkeypatch):
    # The route tests run on in-memory SQLite with tables straight from the models; the migrations
    # themselves are tested against Postgres in test_migrations.py.
    monkeypatch.setattr(db_module, "engine", test_engine)
    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture
def client(setup_db):
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
