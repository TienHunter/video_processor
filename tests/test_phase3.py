from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from config import Settings
from core.media_probe import MediaMetadata
from core.phase3 import Phase3Executor
from core.project_service import ProjectService
from db import Database


class FakeRenderer:
    def cut(self, source, destination, start_ms, end_ms):
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"v" * 2048)
        return destination
    def burn_subtitles(self, source, subtitle, destination):
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"r" * 2048)
        return destination


class Phase3Tests(unittest.TestCase):
    def test_subtitles_disabled_skips_whisper_and_only_cuts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "downloads" / "channel" / "plain-video.mp4"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"source")
            settings = Settings(
                data_dir=root / "data", database_path=root / "data" / "db.sqlite",
                log_dir=root / "logs", input_dirs=(root / "downloads",),
                output_dir=root / "output", subtitle_enabled=False,
                translate_enabled=True, segment_target_seconds=30,
            )
            database = Database(settings.database_path)
            database.migrate()
            created = ProjectService(database, settings).create_from_file(
                source, MediaMetadata(duration_ms=35_000, has_video=True, has_audio=True),
            )
            with database.connect() as connection:
                project = connection.execute(
                    "SELECT * FROM processing_projects WHERE id=?", (created.project_id,),
                ).fetchone()
                skipped = connection.execute(
                    "SELECT status FROM pipeline_steps WHERE project_id=? AND step_name IN "
                    "('extract_audio','transcribe','translate','build_subtitles')",
                    (created.project_id,),
                ).fetchall()
            self.assertEqual("plan_segments", project["current_step"])
            self.assertFalse(project["subtitle_enabled"])
            self.assertFalse(project["translate_enabled"])
            self.assertTrue(all(row["status"] == "completed" for row in skipped))

            executor = Phase3Executor(database, settings)
            executor.renderer = FakeRenderer()
            for _ in range(4):
                self.assertTrue(executor.process_next())
                self.assertIsNone(executor.last_error)
            output = Path(project["output_dir"])
            self.assertFalse((output / "subtitles").exists())
            self.assertFalse((output / "segment_subtitles").exists())
            self.assertFalse((output / "rendered").exists())
            self.assertEqual(2, len(list((output / "segments").glob("*.mp4"))))

    def test_fixed_cut_render_and_finalize(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "downloads" / "channel" / "CJAiJO9DDns.mp4"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"source")
            settings = Settings(
                data_dir=root / "data", database_path=root / "data" / "db.sqlite",
                log_dir=root / "logs", input_dirs=(root / "downloads",),
                output_dir=root / "output", translate_enabled=False,
                segment_target_seconds=30, subtitle_mode="both",
            )
            database = Database(settings.database_path)
            database.migrate()
            created = ProjectService(database, settings).create_from_file(
                source, MediaMetadata(duration_ms=65_500, has_video=True, has_audio=True),
            )
            with database.connect() as connection:
                connection.execute(
                    "UPDATE processing_projects SET current_step='plan_segments',status='queued' WHERE id=?",
                    (created.project_id,),
                )
                connection.execute(
                    "INSERT INTO transcript_cues(project_id,cue_index,start_ms,end_ms,original_text) "
                    "VALUES (?,?,?,?,?)", (created.project_id, 0, 29_000, 31_000, "Qua mốc cắt"),
                )
            executor = Phase3Executor(database, settings)
            executor.renderer = FakeRenderer()
            for _ in range(4):
                self.assertTrue(executor.process_next())
                self.assertIsNone(executor.last_error)
            self.assertFalse(executor.process_next())
            with database.connect() as connection:
                project = connection.execute(
                    "SELECT * FROM processing_projects WHERE id=?", (created.project_id,),
                ).fetchone()
                segments = connection.execute(
                    "SELECT * FROM video_segments WHERE project_id=? ORDER BY segment_index",
                    (created.project_id,),
                ).fetchall()
            self.assertEqual("completed", project["status"])
            self.assertEqual([(0, 30_000), (30_000, 60_000), (60_000, 65_500)], [
                (s["start_ms"], s["end_ms"]) for s in segments
            ])
            output = Path(project["output_dir"])
            self.assertTrue((output / "manifest.json").is_file())
            first = (output / "segment_subtitles" / "001.srt").read_text(encoding="utf-8-sig")
            second = (output / "segment_subtitles" / "002.srt").read_text(encoding="utf-8-sig")
            self.assertIn("00:00:29,000 --> 00:00:30,000", first)
            self.assertIn("00:00:00,000 --> 00:00:01,000", second)
