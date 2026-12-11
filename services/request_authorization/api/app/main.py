from fastapi import FastAPI
from .routes import buckets, config, domains, robots, status

# The tables come from the migrations (python -m app.migrate, run by the chart's migration job before
# this API or the gRPC server starts); the API never creates or alters them.
app = FastAPI(
    title="Request Authorization API",
    description="Management API for the request authorization permit service.",
    version="0.1.0",
)

app.include_router(domains.router, prefix="/api")
app.include_router(buckets.router, prefix="/api")
app.include_router(robots.router, prefix="/api")
app.include_router(config.router, prefix="/api")
app.include_router(status.router, prefix="/api")


@app.get("/health", tags=["ops"])
def health():
    return {"status": "ok"}
