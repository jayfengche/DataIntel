"""Session listing, switching and workspace restore."""

from __future__ import annotations

from pathlib import Path

from backend.storage.database import get_storage
from backend.tools.registry import get_tool_registry


class SessionService:
    def __init__(self) -> None:
        self.storage = get_storage()
        self.tools = get_tool_registry()

    def list_sessions(self, limit: int = 50, *, with_summary_only: bool = True) -> list[dict]:
        sessions = self.storage.list_sessions(limit=limit)
        if not with_summary_only:
            return sessions
        return [s for s in sessions if (s.get("latest_summary") or "").strip()]

    def purge_empty_sessions(self, keep_session_id: str | None = None) -> int:
        return self.storage.purge_sessions_without_summary(keep_session_id)

    def delete_session(self, session_id: str) -> None:
        self.storage.delete_session(session_id)

    def load_workspace(self, session_id: str) -> dict:
        workspace = self.storage.get_session_workspace(session_id)
        if not workspace:
            raise ValueError(f"会话不存在: {session_id}")

        dataset_id = workspace["session"].get("active_dataset_id")
        if dataset_id:
            info = self.storage.get_dataset(dataset_id)
            if info:
                _, file_path = info
                if Path(file_path).exists():
                    self.tools.execute(
                        "read_dataset",
                        session_id,
                        {
                            "file_path": file_path,
                            "dataset_id": dataset_id,
                            "preview_rows": 20,
                        },
                    )
        return workspace

    def list_tasks(self, session_id: str, limit: int = 50) -> list[dict]:
        with self.storage.connect() as conn:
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

    def get_task_detail(self, task_id: str) -> dict:
        task = self.storage.get_task(task_id)
        if not task:
            raise ValueError(f"任务不存在: {task_id}")
        return task.model_dump()


_session_service: SessionService | None = None


def get_session_service() -> SessionService:
    global _session_service
    if _session_service is None:
        _session_service = SessionService()
    return _session_service
