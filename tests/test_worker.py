from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from config import Settings
from core.media_probe import MediaMetadata
from core.project_service import ProjectService
from core.worker import WorkerState
from db import Database


class WorkerStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        source = root / "source.mp4"
        source.write_bytes(b"video")
        settings = Settings(
            data_dir=root, database_path=root / "db.sqlite", log_dir=root / "logs",
            input_dirs=(root,), output_dir=root / "out",
        )
        self.db = Database(settings.database_path)
        self.db.migrate()
        self.project_id = ProjectService(self.db, settings).create_from_file(
            source, MediaMetadata(1000, True, True)
        ).project_id
        self.worker = WorkerState(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def status(self) -> str:
        with self.db.connect() as connection:
            return str(connection.execute(
                "SELECT status FROM processing_projects WHERE id=?", (self.project_id,)
            ).fetchone()[0])

    def test_claim_pause_resume_cancel_and_retry(self):
        claimed = self.worker.claim_next()
        self.assertEqual(self.project_id, claimed["id"])
        self.assertEqual("processing", self.status())
        self.worker.pause(self.project_id)
        self.assertEqual("paused", self.status())
        self.worker.resume(self.project_id)
        self.assertEqual("queued", self.status())
        self.worker.cancel(self.project_id)
        self.assertEqual("cancelled", self.status())
        self.worker.retry(self.project_id)
        self.assertEqual("queued", self.status())

    def test_restart_recovers_processing_project_and_step(self):
        with self.db.connect() as connection:
            connection.execute(
                "UPDATE processing_projects SET status='processing' WHERE id=?", (self.project_id,)
            )
            connection.execute(
                "UPDATE pipeline_steps SET status='processing' WHERE project_id=? AND step_name='extract_audio'",
                (self.project_id,),
            )
        self.assertEqual(1, self.worker.recover_interrupted())
        self.assertEqual("queued", self.status())
        with self.db.connect() as connection:
            step = connection.execute(
                "SELECT status FROM pipeline_steps WHERE project_id=? AND step_name='extract_audio'",
                (self.project_id,),
            ).fetchone()
        self.assertEqual("pending", step["status"])

    def test_failure_uses_backoff_then_stops(self):
        self.assertEqual("retry_wait", self.worker.record_failure(self.project_id, "timeout", 2, 30))
        with self.db.connect() as connection:
            first = connection.execute(
                "SELECT retry_count, next_attempt_at FROM processing_projects WHERE id=?", (self.project_id,)
            ).fetchone()
        self.assertEqual(1, first["retry_count"])
        self.assertIsNotNone(first["next_attempt_at"])
        self.assertEqual("retry_wait", self.worker.record_failure(self.project_id, "timeout", 2, 30))
        self.assertEqual("failed", self.worker.record_failure(self.project_id, "timeout", 2, 30))
        self.assertEqual("failed", self.status())


if __name__ == "__main__":
    unittest.main()
