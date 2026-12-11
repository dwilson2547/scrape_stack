import os
import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from app.models import Base
from app.database import override_engine
from app.storage import override_storage, reset_storage
from app.storage.local import LocalStorage


@pytest.fixture
def app(tmp_path):
    import app.metrics as m_module
    m_module._unregister_prometheus_reader()

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    override_engine(engine)
    override_storage(LocalStorage(str(tmp_path / "storage")))

    from app.main import app as fastapi_app
    return fastapi_app


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c
    reset_storage()


@pytest.fixture(scope="session")
def s3_endpoint():
    """moto's S3 server in a thread: no Docker needed. (These tests used a MinIO container, and were
    skipped once the minio/minio image stopped being pullable from Docker Hub.)"""
    from moto.server import ThreadedMotoServer

    server = ThreadedMotoServer(ip_address="127.0.0.1", port=0)
    server.start()
    host, port = server.get_host_and_port()
    yield f"http://{host}:{port}"
    server.stop()


@pytest.fixture
def s3_client(s3_endpoint, tmp_path):
    from app.storage.s3 import S3Storage
    override_storage(S3Storage(
        bucket="test-imgcache",
        endpoint_url=s3_endpoint,
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
    ))
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    override_engine(engine)

    from app.main import app as fastapi_app
    with TestClient(fastapi_app) as c:
        yield c
    reset_storage()
