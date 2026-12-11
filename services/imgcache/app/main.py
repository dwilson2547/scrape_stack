from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.responses import Response
from app.config import settings, load_storage_config
from app.database import get_engine
from app import metrics as m
from app.storage import init_storage, reset_storage

@asynccontextmanager
async def lifespan(app: FastAPI):
    # The tables come from the migrations (`python -m app.migrate`, the chart's migration job), not from here.
    get_engine()
    m.init_metrics(settings.otel_service_name, settings.otel_exporter_otlp_endpoint)
    storage_cfg = load_storage_config(settings.config_path)
    init_storage(storage_cfg)
    yield
    m.shutdown_metrics()
    reset_storage()


app = FastAPI(title="imgcache", lifespan=lifespan)

from app.routes.cache import router
from app.routes.browse import router as browse_router
app.include_router(router)
app.include_router(browse_router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/metrics")
def prometheus_metrics():
    from prometheus_client import CONTENT_TYPE_LATEST
    return Response(m.get_metrics_output(), media_type=CONTENT_TYPE_LATEST)
