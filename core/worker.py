from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from db import Database


RUNNABLE_STATES = ("queued", "retry_wait")


class WorkerState:
    """Quản lý claim/recovery; executor media sẽ được nối ở các giai đoạn sau."""

    def __init__(self, database: Database):
        self.database = database

    def recover_interrupted(self) -> int:
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE processing_projects
                SET status = 'queued', error_message = NULL, updated_at = CURRENT_TIMESTAMP
                WHERE status = 'processing'
                """
            )
            connection.execute(
                "UPDATE pipeline_steps SET status = 'pending', started_at = NULL "
                "WHERE status = 'processing'"
            )
            return cursor.rowcount

    def claim_next(self, current_steps: tuple[str, ...] | None = None) -> sqlite3.Row | None:
        now = _sqlite_timestamp(datetime.now(timezone.utc))
        with self.database.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            sql = """
                SELECT * FROM processing_projects
                WHERE (status = 'queued'
                   OR (status = 'retry_wait' AND (next_attempt_at IS NULL OR next_attempt_at <= ?)))
            """
            params: list[object] = [now]
            if current_steps:
                sql += " AND current_step IN (" + ",".join("?" for _ in current_steps) + ")"
                params.extend(current_steps)
            sql += " ORDER BY CASE status WHEN 'queued' THEN 0 ELSE 1 END, created_at, id LIMIT 1"
            row = connection.execute(sql, params).fetchone()
            if row is None:
                return None
            connection.execute(
                "UPDATE processing_projects SET status='processing', started_at=COALESCE(started_at, "
                "CURRENT_TIMESTAMP), updated_at=CURRENT_TIMESTAMP WHERE id=?", (row["id"],),
            )
            return connection.execute(
                "SELECT * FROM processing_projects WHERE id=?", (row["id"],)
            ).fetchone()

    def pause(self, project_id: int) -> None:
        self._set_status(project_id, "paused")

    def resume(self, project_id: int) -> None:
        self._set_status(project_id, "queued", clear_error=True)

    def cancel(self, project_id: int) -> None:
        self._set_status(project_id, "cancelled")

    def retry(self, project_id: int) -> None:
        with self.database.connect() as connection:
            connection.execute(
                "UPDATE processing_projects SET status='queued', retry_count=0, next_attempt_at=NULL, "
                "error_message=NULL, updated_at=CURRENT_TIMESTAMP WHERE id=?", (project_id,),
            )

    def record_failure(
        self, project_id: int, message: str, max_retries: int, retry_base_seconds: int
    ) -> str:
        """Đưa lỗi tạm thời vào backoff, hoặc đánh dấu failed khi hết lượt."""
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT retry_count FROM processing_projects WHERE id=?", (project_id,)
            ).fetchone()
            if row is None:
                raise ValueError(f"Project không tồn tại: {project_id}")
            retry_count = int(row["retry_count"]) + 1
            if retry_count > max_retries:
                status, next_attempt = "failed", None
            else:
                delay = retry_base_seconds * (2 ** (retry_count - 1))
                status = "retry_wait"
                next_attempt = _sqlite_timestamp(datetime.now(timezone.utc) + timedelta(seconds=delay))
            connection.execute(
                """
                UPDATE processing_projects
                SET status=?, retry_count=?, next_attempt_at=?, error_message=?,
                    updated_at=CURRENT_TIMESTAMP
                WHERE id=?
                """,
                (status, retry_count, next_attempt, message, project_id),
            )
            return status

    def _set_status(self, project_id: int, status: str, clear_error: bool = False) -> None:
        with self.database.connect() as connection:
            connection.execute(
                "UPDATE processing_projects SET status=?, error_message=CASE WHEN ? THEN NULL ELSE "
                "error_message END, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (status, int(clear_error), project_id),
            )


def _sqlite_timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
