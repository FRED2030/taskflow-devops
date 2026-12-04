"""TaskFlow API: a small task service used to demonstrate a full DevOps pipeline."""

import logging
import os
import time
from threading import Lock
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field

APP_VERSION = os.getenv("APP_VERSION", "dev")

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format='{"time":"%(asctime)s","level":"%(levelname)s","msg":"%(message)s"}',
)
log = logging.getLogger("taskflow")

REQUESTS = Counter("http_requests_total", "Total HTTP requests", ["method", "path", "status"])
LATENCY = Histogram("http_request_duration_seconds", "HTTP request latency", ["method", "path"])

app = FastAPI(title="TaskFlow API", version=APP_VERSION)


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    done: bool = False


class Task(TaskIn):
    id: str


_tasks: dict[str, Task] = {}
_lock = Lock()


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
    """Liveness probe."""
    return {"status": "ok"}


@app.get("/ready")
def ready():
    """Readiness probe."""
    return {"status": "ready", "version": APP_VERSION}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/api/tasks", response_model=list[Task])
def list_tasks():
    return list(_tasks.values())


@app.post("/api/tasks", response_model=Task, status_code=201)
def create_task(task: TaskIn):
    new = Task(id=uuid4().hex, **task.model_dump())
    with _lock:
        _tasks[new.id] = new
    log.info("task created id=%s", new.id)
    return new


@app.get("/api/tasks/{task_id}", response_model=Task)
def get_task(task_id: str):
    task = _tasks.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@app.put("/api/tasks/{task_id}", response_model=Task)
def update_task(task_id: str, task: TaskIn):
    with _lock:
        if task_id not in _tasks:
            raise HTTPException(status_code=404, detail="Task not found")
        updated = Task(id=task_id, **task.model_dump())
        _tasks[task_id] = updated
    return updated


@app.delete("/api/tasks/{task_id}", status_code=204)
def delete_task(task_id: str):
    with _lock:
        if _tasks.pop(task_id, None) is None:
            raise HTTPException(status_code=404, detail="Task not found")
    return Response(status_code=204)
