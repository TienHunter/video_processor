from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from config import Settings
from core.media_probe import MediaMetadata, ProbeError
from core.project_service import ProjectService, make_source_key, parse_video_id
from core.scanner import Scanner
from db import Database


class FakeProbe:
    def __init__(self):
        self.calls = 0

    def probe(self, path: Path) -> MediaMetadata:
        self.calls += 1
        if path.name.startswith("broken"):
            raise ProbeError("file hỏng")
        return MediaMetadata(duration_ms=12_345, has_video=True, has_audio=True)


class ScannerTests(unittest.TestCase):
    def test_parse_plain_tracker_video_id(self):
        self.assertEqual(parse_video_id(Path("CJAiJO9DDns.mp4")), "CJAiJO9DDns")

    def test_parse_bracketed_video_id(self):
        self.assertEqual(
            parse_video_id(Path("Tên video [CJAiJO9DDns].mp4")),
            "CJAiJO9DDns",
        )

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.input_dir = root / "downloads"
        self.output_dir = root / "output"
        self.data_dir = root / "data"
        self.input_dir.mkdir()
        self.settings = Settings(
            data_dir=self.data_dir,
            database_path=self.data_dir / "test.db",
            log_dir=self.data_dir / "logs",
            input_dirs=(self.input_dir,),
            output_dir=self.output_dir,
            file_stable_seconds=30,
        )
        self.db = Database(self.settings.database_path)
        self.db.migrate()
        self.clock_value = 0.0
        self.probe = FakeProbe()
        self.scanner = Scanner(
            self.settings, ProjectService(self.db, self.settings), self.probe,
            clock=lambda: self.clock_value,
        )

    def tearDown(self):
        self.temp.cleanup()

    def count_projects(self) -> int:
        with self.db.connect() as connection:
            return int(connection.execute("SELECT COUNT(*) FROM processing_projects").fetchone()[0])

    def test_only_ingests_stable_file_once(self):
        channel = self.input_dir / "channel-A"
        channel.mkdir()
        video = channel / "Tiêu đề [Abc_123-xyz].mp4"
        video.write_bytes(b"video-data")

        self.assertEqual([], self.scanner.scan_once())
        self.clock_value = 29
        self.assertEqual([], self.scanner.scan_once())
        self.clock_value = 30
        results = self.scanner.scan_once()
        self.assertEqual(1, len(results))
        self.assertTrue(results[0].created)
        self.assertEqual(1, self.count_projects())

        self.clock_value = 60
        self.scanner.scan_once()
        self.clock_value = 90
        self.scanner.scan_once()
        self.assertEqual(1, self.count_projects())
        self.assertEqual(1, self.probe.calls)
        with self.db.connect() as connection:
            row = connection.execute("SELECT * FROM processing_projects").fetchone()
            steps = connection.execute(
                "SELECT step_name, status FROM pipeline_steps WHERE project_id=? ORDER BY id", (row["id"],)
            ).fetchall()
        self.assertEqual("Abc_123-xyz", row["youtube_video_id"])
        self.assertEqual("channel-A", row["channel_id"])
        self.assertEqual("vi", row["target_language"])
        self.assertEqual("completed", steps[0]["status"])
        self.assertEqual(9, len(steps))

    def test_changed_file_restarts_stability_window(self):
        video = self.input_dir / "growing.mp4"
        video.write_bytes(b"a")
        self.scanner.scan_once()
        self.clock_value = 20
        video.write_bytes(b"larger")
        self.scanner.scan_once()
        self.clock_value = 49
        self.assertEqual([], self.scanner.scan_once())
        self.clock_value = 50
        self.assertEqual(1, len(self.scanner.scan_once()))

    def test_part_and_unsupported_files_are_ignored(self):
        (self.input_dir / "video.mp4.part").write_bytes(b"partial")
        (self.input_dir / "notes.txt").write_text("x", encoding="utf-8")
        self.scanner.scan_once()
        self.clock_value = 60
        self.scanner.scan_once()
        self.assertEqual(0, self.count_projects())
        self.assertEqual(0, self.probe.calls)

    def test_broken_video_is_not_created(self):
        (self.input_dir / "broken.mp4").write_bytes(b"bad")
        self.scanner.scan_once()
        self.clock_value = 30
        self.scanner.scan_once()
        self.assertEqual(0, self.count_projects())

    def test_source_key_and_video_id(self):
        path = self.input_dir / "name [123456789_-].mp4"
        self.assertEqual("123456789_-", parse_video_id(path))
        self.assertIsNone(parse_video_id(self.input_dir / "name [short].mp4"))
        self.assertEqual(make_source_key(path, 4, 1.5), make_source_key(path, 4, 1.5))


if __name__ == "__main__":
    unittest.main()
