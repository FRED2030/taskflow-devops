"""TaskFlow API: a small task service used to demonstrate a full DevOps pipeline."""

import logging
import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from app.store import Store, Task, TaskIn, create_store

APP_VERSION = os.getenv("APP_VERSION", "dev")

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format='{"time":"%(asctime)s","level":"%(levelname)s","msg":"%(message)s"}',
)
log = logging.getLogger("taskflow")

REQUESTS = Counter("http_requests_total", "Total HTTP requests", ["method", "path", "status"])
LATENCY = Histogram("http_request_duration_seconds", "HTTP request latency", ["method", "path"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.store = create_store()
    log.info("store=%s version=%s", type(app.state.store).__name__, APP_VERSION)
    yield
    app.state.store.close()


app = FastAPI(title="TaskFlow API", version=APP_VERSION, lifespan=lifespan)


def store() -> Store:
    return app.state.store


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    route = request.scope.get("route")
    path = route.path if route else "unmatched"
    LATENCY.labels(request.method, path).observe(time.perf_counter() - start)
    REQUESTS.labels(request.method, path, str(response.status_code)).inc()
    return response


@app.get("/health")
def health():
    """Liveness probe: the process is up. Does not check dependencies."""
    return {"status": "ok"}


@app.get("/ready")
def ready():
    """Readiness probe: the database (if any) is reachable."""
    try:
        store().ping()
    except Exception as exc:
        log.warning("readiness check failed: %s", exc)
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return {"status": "ready", "version": APP_VERSION}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/api/tasks", response_model=list[Task])
def list_tasks():
    return store().list()


@app.post("/api/tasks", response_model=Task, status_code=201)
def create_task(task: TaskIn):
    new = store().create(task)
    log.info("task created id=%s", new.id)
    return new


@app.get("/api/tasks/{task_id}", response_model=Task)
def get_task(task_id: str):
    task = store().get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@app.put("/api/tasks/{task_id}", response_model=Task)
def update_task(task_id: str, task: TaskIn):
    updated = store().update(task_id, task)
    if updated is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return updated


@app.delete("/api/tasks/{task_id}", status_code=204)
def delete_task(task_id: str):
    if not store().delete(task_id):
        raise HTTPException(status_code=404, detail="Task not found")
    return Response(status_code=204)
