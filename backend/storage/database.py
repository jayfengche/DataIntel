"""SQLite persistence layer."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from backend.config.settings import get_settings
from backend.models.schemas import (
    ConversationTurn,
    DatasetProfile,
    ExecutionLogEntry,
    SessionSnapshot,
    TaskContext,
    TaskStatus,
    new_id,
    utc_now,
)


def _json_dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


def _json_loads(raw: str | None) -> Any:
    if not raw:
        return None
    return json.loads(raw)


class Storage:
    def __init__(self, db_path: Path | None = None) -> None:
        settings = get_settings()
        self.db_path = db_path or settings.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    active_dataset_id TEXT,
                    latest_task_id TEXT,
                    latest_summary TEXT,
                    status TEXT,
                    updated_at TEXT
                );
                CREATE TABLE IF NOT EXISTS datasets (
                    dataset_id TEXT PRIMARY KEY,
                    session_id TEXT,
                    file_name TEXT,
                    file_path TEXT,
                    profile_json TEXT,
                    created_at TEXT
                );
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    session_id TEXT,
                    dataset_id TEXT,
                    user_question TEXT,
                    status TEXT,
                    context_json TEXT,
                    created_at TEXT,
                    updated_at TEXT
                );
                CREATE TABLE IF NOT EXISTS execution_logs (
                    log_id TEXT PRIMARY KEY,
                    task_id TEXT,
                    step_name TEXT,
                    actor_type TEXT,
                    actor_name TEXT,
                    input_summary TEXT,
                    output_summary TEXT,
                    status TEXT,
                    duration_ms INTEGER,
                    error_message TEXT,
                    created_at TEXT
                );
                CREATE TABLE IF NOT EXISTS conversation_turns (
                    turn_id TEXT PRIMARY KEY,
                    session_id TEXT,
                    task_id TEXT,
                    user_message TEXT,
                    system_response TEXT,
                    created_at TEXT
                );
                """
            )

    def create_session(self) -> SessionSnapshot:
        snapshot = SessionSnapshot(session_id=new_id("sess"))
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions (session_id, active_dataset_id, latest_task_id,
                    latest_summary, status, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot.session_id,
                    snapshot.active_dataset_id,
                    snapshot.latest_task_id,
                    snapshot.latest_summary,
                    snapshot.status,
                    snapshot.updated_at.isoformat(),
                ),
            )
        return snapshot

    def get_session(self, session_id: str) -> SessionSnapshot | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
        if not row:
            return None
        return SessionSnapshot(
            session_id=row["session_id"],
            active_dataset_id=row["active_dataset_id"],
            latest_task_id=row["latest_task_id"],
            latest_summary=row["latest_summary"] or "",
            status=row["status"] or "active",
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    def list_sessions(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT session_id, active_dataset_id, latest_task_id,
                       latest_summary, status, updated_at
                FROM sessions
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            {
                "session_id": row["session_id"],
                "active_dataset_id": row["active_dataset_id"],
                "latest_task_id": row["latest_task_id"],
                "latest_summary": row["latest_summary"] or "",
                "status": row["status"] or "active",
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]

    def get_session_workspace(self, session_id: str) -> dict[str, Any] | None:
        snapshot = self.get_session(session_id)
        if not snapshot:
            return None

        dataset_profile: dict[str, Any] | None = None
        if snapshot.active_dataset_id:
            info = self.get_dataset(snapshot.active_dataset_id)
            if info:
                dataset_profile = info[0].model_dump()

        latest_task: dict[str, Any] | None = None
        if snapshot.latest_task_id:
            task = self.get_task(snapshot.latest_task_id)
            if task:
                latest_task = task.model_dump()

        return {
            "session": snapshot.model_dump(),
            "dataset_profile": dataset_profile,
            "latest_task": latest_task,
        }

    def update_session(self, snapshot: SessionSnapshot) -> None:
        snapshot.updated_at = utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE sessions SET active_dataset_id=?, latest_task_id=?,
                    latest_summary=?, status=?, updated_at=?
                WHERE session_id=?
                """,
                (
                    snapshot.active_dataset_id,
                    snapshot.latest_task_id,
                    snapshot.latest_summary,
                    snapshot.status,
                    snapshot.updated_at.isoformat(),
                    snapshot.session_id,
                ),
            )

    def save_dataset(
        self, session_id: str, file_name: str, file_path: str, profile: DatasetProfile
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO datasets
                (dataset_id, session_id, file_name, file_path, profile_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    profile.dataset_id,
                    session_id,
                    file_name,
                    file_path,
                    _json_dumps(profile.model_dump()),
                    utc_now().isoformat(),
                ),
            )

    def get_dataset(self, dataset_id: str) -> tuple[DatasetProfile, str] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT profile_json, file_path FROM datasets WHERE dataset_id = ?",
                (dataset_id,),
            ).fetchone()
        if not row:
            return None
        profile = DatasetProfile.model_validate(_json_loads(row["profile_json"]))
        return profile, row["file_path"]

    def save_task(self, context: TaskContext, dataset_id: str | None = None) -> None:
        now = utc_now().isoformat()
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT task_id FROM tasks WHERE task_id = ?", (context.task_id,)
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE tasks SET status=?, context_json=?, updated_at=?
                    WHERE task_id=?
                    """,
                    (
                        context.status.value,
                        _json_dumps(context.model_dump()),
                        now,
                        context.task_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO tasks
                    (task_id, session_id, dataset_id, user_question, status,
                     context_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        context.task_id,
                        context.session_id,
                        dataset_id,
                        context.user_question,
                        context.status.value,
                        _json_dumps(context.model_dump()),
                        now,
                        now,
                    ),
                )

    def get_task(self, task_id: str) -> TaskContext | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT context_json FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
        if not row:
            return None
        return TaskContext.model_validate(_json_loads(row["context_json"]))

    def list_tasks_for_session(
        self, session_id: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT task_id, user_question, status, created_at, updated_at
                FROM tasks
                WHERE session_id = ?
                ORDER BY created_at ASC
                LIMIT ?
                """,
                (session_id, limit),
            ).fetchall()
        return [
            {
                "task_id": row["task_id"],
                "user_question": row["user_question"],
                "status": row["status"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]

    def add_log(self, entry: ExecutionLogEntry) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO execution_logs
                (log_id, task_id, step_name, actor_type, actor_name,
                 input_summary, output_summary, status, duration_ms,
                 error_message, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.log_id,
                    entry.task_id,
                    entry.step_name,
                    entry.actor_type,
                    entry.actor_name,
                    _json_dumps(entry.input_summary),
                    _json_dumps(entry.output_summary),
                    entry.status,
                    entry.duration_ms,
                    entry.error_message,
                    entry.created_at.isoformat(),
                ),
            )

    def get_logs(self, task_id: str) -> list[ExecutionLogEntry]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM execution_logs WHERE task_id = ?
                ORDER BY created_at ASC
                """,
                (task_id,),
            ).fetchall()
        entries: list[ExecutionLogEntry] = []
        for row in rows:
            entries.append(
                ExecutionLogEntry(
                    log_id=row["log_id"],
                    task_id=row["task_id"],
                    step_name=row["step_name"],
                    actor_type=row["actor_type"],
                    actor_name=row["actor_name"],
                    input_summary=_json_loads(row["input_summary"]) or {},
                    output_summary=_json_loads(row["output_summary"]) or {},
                    status=row["status"],
                    duration_ms=row["duration_ms"],
                    error_message=row["error_message"],
                    created_at=datetime.fromisoformat(row["created_at"]),
                )
            )
        return entries

    def add_turn(self, turn: ConversationTurn) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO conversation_turns
                (turn_id, session_id, task_id, user_message, system_response, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    turn.turn_id,
                    turn.session_id,
                    turn.task_id,
                    turn.user_message,
                    turn.system_response,
                    turn.created_at.isoformat(),
                ),
            )

    def get_turns(self, session_id: str, limit: int = 20) -> list[ConversationTurn]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM conversation_turns WHERE session_id = ?
                ORDER BY created_at DESC LIMIT ?
                """,
                (session_id, limit),
            ).fetchall()
        turns: list[ConversationTurn] = []
        for row in reversed(rows):
            turns.append(
                ConversationTurn(
                    turn_id=row["turn_id"],
                    session_id=row["session_id"],
                    task_id=row["task_id"],
                    user_message=row["user_message"],
                    system_response=row["system_response"],
                    created_at=datetime.fromisoformat(row["created_at"]),
                )
            )
        return turns

    def delete_session(self, session_id: str) -> None:
        with self.connect() as conn:
            task_rows = conn.execute(
                "SELECT task_id FROM tasks WHERE session_id = ?", (session_id,)
            ).fetchall()
            task_ids = [row["task_id"] for row in task_rows]
            for task_id in task_ids:
                conn.execute(
                    "DELETE FROM execution_logs WHERE task_id = ?", (task_id,)
                )
            conn.execute("DELETE FROM tasks WHERE session_id = ?", (session_id,))
            conn.execute(
                "DELETE FROM conversation_turns WHERE session_id = ?", (session_id,)
            )
            conn.execute("DELETE FROM datasets WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))

    def purge_sessions_without_summary(self, keep_session_id: str | None = None) -> int:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT session_id FROM sessions
                WHERE latest_summary IS NULL OR TRIM(latest_summary) = ''
                """
            ).fetchall()
        deleted = 0
        for row in rows:
            sid = row["session_id"]
            if keep_session_id and sid == keep_session_id:
                continue
            self.delete_session(sid)
            deleted += 1
        return deleted


_storage: Storage | None = None


def reset_storage() -> None:
    """Clear cached storage singleton (e.g. after code hot-reload)."""
    global _storage
    _storage = None


def get_storage() -> Storage:
    global _storage
    if _storage is None:
        _storage = Storage()
    return _storage
