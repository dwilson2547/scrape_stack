"""
Shared pytest fixtures.

The module-level ``test_app`` / ``client`` fixtures stand up an in-memory
SQLite database and a temporary local storage directory so every test
runs in full isolation without touching the filesystem outside of tmp.
"""

import os

# Set these before any app modules are imported so pydantic-settings picks them up.
os.environ.setdefault("STORAGE_BACKEND", "local")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("LOCAL_STORAGE_PATH", "/tmp/webcache_test")

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture()
def tmp_storage_dir(tmp_path: Path) -> Path:
    return tmp_path / "cache"


@pytest.fixture()
def app(tmp_storage_dir: Path):
    """
    Return a FastAPI app wired to an in-memory SQLite DB and a temporary
    local storage directory.
    """
    import app.database as db_module
    from sqlalchemy.pool import StaticPool

    from app.database import Base, get_db
    from app.main import app as fastapi_app
    from app.storage import override_storage, reset_storage
    from app.storage.local import LocalStorage

    # In-memory SQLite engine shared across all connections via StaticPool
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=test_engine)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    # Patch the lazy singletons so the lifespan's create_all also targets the test DB
    db_module._engine = test_engine
    db_module._SessionLocal = TestSession

    def override_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    fastapi_app.dependency_overrides[get_db] = override_db
    override_storage(LocalStorage(tmp_storage_dir))

    yield fastapi_app

    fastapi_app.dependency_overrides.clear()
    reset_storage()
    # Reset lazy singletons so the next test gets a fresh DB
    db_module._engine = None
    db_module._SessionLocal = None


@pytest.fixture()
def client(app):
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------------------
# S3-compatible test server (session-scoped so it starts once)
# ---------------------------------------------------------------------------

class _S3Server:
    """moto's S3 server in a thread: no Docker needed. (These tests used a MinIO container until
    the minio/minio image stopped being pullable from Docker Hub.)"""

    access_key = "testing"
    secret_key = "testing"

    def __init__(self, server, endpoint: str):
        self._server = server
        self.endpoint = endpoint


@pytest.fixture(scope="session")
def s3_server():
    from moto.server import ThreadedMotoServer

    server = ThreadedMotoServer(ip_address="127.0.0.1", port=0)
    server.start()
    host, port = server.get_host_and_port()
    yield _S3Server(server, f"http://{host}:{port}")
    server.stop()


@pytest.fixture()
def s3_app(s3_server, tmp_path: Path):
    """
    Return a FastAPI app wired to an in-memory SQLite DB and S3 storage.
    """
    import boto3
    from sqlalchemy.pool import StaticPool

    from app.database import Base, get_db
    from app.main import app as fastapi_app
    from app.storage import override_storage, reset_storage
    from app.storage.s3 import S3Storage

    bucket = "test-webcache"
    endpoint = s3_server.endpoint
    s3 = boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=s3_server.access_key,
        aws_secret_access_key=s3_server.secret_key,
        region_name="us-east-1",
    )
    try:
        s3.create_bucket(Bucket=bucket)
    except s3.exceptions.BucketAlreadyOwnedByYou:
        pass

    # Patch settings so S3Storage picks up the test S3 server
    import app.config as cfg_module

    original = cfg_module.settings
    cfg_module.settings = cfg_module.Settings(
        storage_backend="s3",
        s3_bucket=bucket,
        s3_endpoint_url=endpoint,
        aws_access_key_id=s3_server.access_key,
        aws_secret_access_key=s3_server.secret_key,
    )

    storage = S3Storage()
    # Patch storage settings on the already-created instance
    storage._bucket = bucket
    storage._client = s3

    import app.database as db_module

    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=test_engine)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    db_module._engine = test_engine
    db_module._SessionLocal = TestSession

    def override_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    fastapi_app.dependency_overrides[get_db] = override_db
    override_storage(storage)

    yield fastapi_app

    fastapi_app.dependency_overrides.clear()
    reset_storage()
    db_module._engine = None
    db_module._SessionLocal = None
    cfg_module.settings = original


@pytest.fixture()
def s3_client(s3_app):
    with TestClient(s3_app) as c:
        yield c
