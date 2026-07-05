from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from config import Settings
from core.media_probe import MediaMetadata
from core.phase2 import Phase2Executor
from core.project_service import ProjectService
from core.transcription import Transcript, TranscriptCue
from db import Database


class FakeTranscriber:
    def transcribe(self, audio_path: Path, language=None) -> Transcript:
        return Transcript("en", (
            TranscriptCue(0, 1200, "Hello world", .9),
            TranscriptCue(1300, 2500, "How are you?", .8),
        ))


class FakeTranslator:
    def translate(self, texts, source, target):
        return ["Xin chào thế giới", "Bạn khỏe không?"]


class Phase2Tests(unittest.TestCase):
    def test_transcribe_translate_and_subtitles_are_resumable(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "downloads" / "channel" / "CJAiJO9DDns.mp4"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"video")
            settings = Settings(
                data_dir=root / "data", database_path=root / "data" / "db.sqlite",
                log_dir=root / "logs", input_dirs=(source.parent.parent,),
                output_dir=root / "output", translate_enabled=True,
            )
            database = Database(settings.database_path)
            database.migrate()
            created = ProjectService(database, settings).create_from_file(
                source, MediaMetadata(duration_ms=3000, has_video=True, has_audio=True),
            )
            with database.connect() as connection:
                project = connection.execute(
                    "SELECT output_dir FROM processing_projects WHERE id=?", (created.project_id,),
                ).fetchone()
                audio = Path(project["output_dir"]) / "artifacts" / "audio.wav"
                audio.parent.mkdir(parents=True)
                audio.write_bytes(b"RIFF fake")
                connection.execute(
                    "UPDATE processing_projects SET current_step='transcribe' WHERE id=?",
                    (created.project_id,),
                )
                connection.execute(
                    "UPDATE pipeline_steps SET status='completed' WHERE project_id=? AND step_name='extract_audio'",
                    (created.project_id,),
                )
            executor = Phase2Executor(database, settings, FakeTranscriber(), FakeTranslator())
            self.assertTrue(executor.process_next())
            self.assertIsNone(executor.last_error)
            self.assertTrue(executor.process_next())
            self.assertTrue(executor.process_next())
            self.assertFalse(executor.process_next())
            with database.connect() as connection:
                project = connection.execute(
                    "SELECT * FROM processing_projects WHERE id=?", (created.project_id,),
                ).fetchone()
                cues = connection.execute(
                    "SELECT * FROM transcript_cues WHERE project_id=? ORDER BY cue_index",
                    (created.project_id,),
                ).fetchall()
            self.assertEqual("plan_segments", project["current_step"])
            self.assertEqual("queued", project["status"])
            self.assertEqual("vi", project["target_language"])
            self.assertEqual("Xin chào thế giới", cues[0]["translated_text"])
            subtitle = Path(project["output_dir"]) / "subtitles" / "translated.vi.srt"
            self.assertIn("00:00:00,000 --> 00:00:01,200", subtitle.read_text(encoding="utf-8-sig"))
