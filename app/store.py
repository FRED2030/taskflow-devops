"""Task storage backends: in-memory (local dev, tests) and PostgreSQL (Kubernetes / RDS)."""

import os
from threading import Lock
from typing import Protocol
from uuid import uuid4

from pydantic import BaseModel, Field


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    done: bool = False


class Task(TaskIn):
    id: str


class Store(Protocol):
    def list(self) -> list[Task]: ...
    def create(self, data: TaskIn) -> Task: ...
    def get(self, task_id: str) -> Task | None: ...
    def update(self, task_id: str, data: TaskIn) -> Task | None: ...
    def delete(self, task_id: str) -> bool: ...
    def ping(self) -> None: ...
    def close(self) -> None: ...


class MemoryStore:
    """Thread-safe dict store. Data is per-process and lost on restart."""

    def __init__(self) -> None:
        self._tasks: dict[str, Task] = {}
        self._lock = Lock()

    def list(self) -> list[Task]:
        return list(self._tasks.values())

    def create(self, data: TaskIn) -> Task:
        task = Task(id=uuid4().hex, **data.model_dump())
        with self._lock:
            self._tasks[task.id] = task
        return task

    def get(self, task_id: str) -> Task | None:
        return self._tasks.get(task_id)

    def update(self, task_id: str, data: TaskIn) -> Task | None:
        with self._lock:
            if task_id not in self._tasks:
                return None
            task = Task(id=task_id, **data.model_dump())
            self._tasks[task_id] = task
        return task

    def delete(self, task_id: str) -> bool:
        with self._lock:
            return self._tasks.pop(task_id, None) is not None

    def ping(self) -> None:
        return None

    def close(self) -> None:
        return None


SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id         TEXT PRIMARY KEY,
    title      VARCHAR(200) NOT NULL,
    done       BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""


class PostgresStore:
    """PostgreSQL store backed by a connection pool."""

    def __init__(self, conninfo: str) -> None:
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        self._pool = ConnectionPool(
            conninfo,
            min_size=1,
            max_size=5,
            kwargs={"row_factory": dict_row},
            open=True,
        )
        with self._pool.connection() as conn:
            conn.execute(SCHEMA)

    def list(self) -> list[Task]:
        with self._pool.connection() as conn:
            rows = conn.execute("SELECT id, title, done FROM tasks ORDER BY created_at").fetchall()
        return [Task(**r) for r in rows]

    def create(self, data: TaskIn) -> Task:
        task = Task(id=uuid4().hex, **data.model_dump())
        with self._pool.connection() as conn:
            conn.execute(
                "INSERT INTO tasks (id, title, done) VALUES (%s, %s, %s)",
                (task.id, task.title, task.done),
            )
        return task

    def get(self, task_id: str) -> Task | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT id, title, done FROM tasks WHERE id = %s", (task_id,)
            ).fetchone()
        return Task(**row) if row else None

    def update(self, task_id: str, data: TaskIn) -> Task | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                "UPDATE tasks SET title = %s, done = %s WHERE id = %s RETURNING id, title, done",
                (data.title, data.done, task_id),
            ).fetchone()
        return Task(**row) if row else None

    def delete(self, task_id: str) -> bool:
        with self._pool.connection() as conn:
            cur = conn.execute("DELETE FROM tasks WHERE id = %s", (task_id,))
        return cur.rowcount > 0

    def ping(self) -> None:
        with self._pool.connection(timeout=2) as conn:
            conn.execute("SELECT 1")

    def close(self) -> None:
        self._pool.close()


def postgres_conninfo_from_env() -> str | None:
    """Build a libpq connection string from DB_* variables, or None if DB_HOST is unset."""
    host = os.getenv("DB_HOST")
    if not host:
        return None
    from psycopg.conninfo import make_conninfo

    return make_conninfo(
        host=host,
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "taskflow"),
        user=os.getenv("DB_USER", "taskflow"),
        password=os.getenv("DB_PASSWORD", ""),
        sslmode=os.getenv("DB_SSLMODE", "prefer"),
        connect_timeout="5",
    )


def create_store() -> Store:
    conninfo = postgres_conninfo_from_env()
    return PostgresStore(conninfo) if conninfo else MemoryStore()
