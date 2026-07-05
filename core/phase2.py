from __future__ import annotations

import json
import logging
from pathlib import Path

from config import Settings
from core.audio import AudioExtractor
from core.subtitles import write_srt, write_vtt
from core.transcription import Transcript, Transcriber
from core.translation import Translator, build_translator
from core.worker import WorkerState
from db import Database


LOGGER = logging.getLogger(__name__)
PHASE2_STEPS = ("extract_audio", "transcribe", "translate", "build_subtitles")
NEXT_STEP = {
    "extract_audio": "transcribe",
    "transcribe": "translate",
    "translate": "build_subtitles",
    "build_subtitles": "plan_segments",
}


class Phase2Executor:
    def __init__(
        self, database: Database, settings: Settings, transcriber: Transcriber,
        translator: Translator | None = None,
    ):
        self.database = database
        self.settings = settings
        self.worker = WorkerState(database)
        self.audio = AudioExtractor(settings.ffmpeg_path)
        self.transcriber = transcriber
        self.translator = translator
        self.last_error: str | None = None

    def process_next(self) -> bool:
        self.last_error = None
        project = self.worker.claim_next(PHASE2_STEPS)
        if project is None:
            return False
        project_id = int(project["id"])
        step = str(project["current_step"])
        try:
            self._mark_step(project_id, step, "processing")
            artifact = self._run_step(project, step)
            next_step = NEXT_STEP[step]
            with self.database.connect() as connection:
                connection.execute(
                    "UPDATE pipeline_steps SET status='completed', progress_percent=100, "
                    "artifact_path=?, error_message=NULL, completed_at=CURRENT_TIMESTAMP "
                    "WHERE project_id=? AND step_name=?",
                    (str(artifact) if artifact else None, project_id, step),
                )
                connection.execute(
                    "UPDATE processing_projects SET status='queued', current_step=?, "
                    "progress_percent=?, error_message=NULL, retry_count=0, next_attempt_at=NULL, "
                    "updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (next_step, self._progress(next_step), project_id),
                )
            return True
        except Exception as exc:
            self.last_error = str(exc)
            LOGGER.exception("Lỗi Giai đoạn 2, project=%s step=%s", project_id, step)
            self._mark_step(project_id, step, "failed", str(exc))
            self.worker.record_failure(
                project_id, str(exc), self.settings.max_step_retries,
                self.settings.retry_base_seconds,
            )
            return True

    def _run_step(self, project, step: str) -> Path | None:
        output = Path(project["output_dir"])
        artifacts = output / "artifacts"
        if step == "extract_audio":
            return self.audio.extract(Path(project["source_path"]), artifacts / "audio.wav")
        if step == "transcribe":
            return self._transcribe(project, artifacts)
        if step == "translate":
            return self._translate(project, artifacts)
        if step == "build_subtitles":
            return self._build_subtitles(project, output)
        raise ValueError(f"Bước không hỗ trợ: {step}")

    def _transcribe(self, project, artifacts: Path) -> Path:
        project_id = int(project["id"])
        with self.database.connect() as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM transcript_cues WHERE project_id=?", (project_id,),
            ).fetchone()[0]
        transcript_path = artifacts / "transcript.json"
        if count and transcript_path.is_file():
            return transcript_path
        result: Transcript = self.transcriber.transcribe(
            artifacts / "audio.wav", project["source_language"],
        )
        artifacts.mkdir(parents=True, exist_ok=True)
        payload = {
            "language": result.language,
            "cues": [cue.__dict__ for cue in result.cues],
        }
        temporary = transcript_path.with_suffix(".tmp.json")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        with self.database.connect() as connection:
            connection.execute("DELETE FROM transcript_cues WHERE project_id=?", (project_id,))
            connection.executemany(
                "INSERT INTO transcript_cues(project_id,cue_index,start_ms,end_ms,original_text,confidence) "
                "VALUES (?,?,?,?,?,?)",
                [(project_id, i, c.start_ms, c.end_ms, c.text, c.confidence)
                 for i, c in enumerate(result.cues)],
            )
            if result.language:
                connection.execute(
                    "UPDATE processing_projects SET source_language=? WHERE id=?",
                    (result.language, project_id),
                )
        temporary.replace(transcript_path)
        return transcript_path

    def _translate(self, project, artifacts: Path) -> Path | None:
        if not bool(project["translate_enabled"]):
            return None
        project_id = int(project["id"])
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT id, original_text, translated_text FROM transcript_cues "
                "WHERE project_id=? ORDER BY cue_index", (project_id,),
            ).fetchall()
        if rows and all(row["translated_text"] for row in rows):
            return artifacts / "translation.json"
        translator = self.translator or build_translator(
            self.settings.translation_provider, self.settings.translation_api_key,
            self.settings.translation_batch_size,
        )
        translated = translator.translate(
            [row["original_text"] for row in rows], project["source_language"],
            project["target_language"],
        )
        if len(translated) != len(rows):
            raise RuntimeError("Số câu dịch không khớp transcript")
        with self.database.connect() as connection:
            connection.executemany(
                "UPDATE transcript_cues SET translated_text=? WHERE id=?",
                [(text, row["id"]) for row, text in zip(rows, translated)],
            )
        path = artifacts / "translation.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(translated, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def _build_subtitles(self, project, output: Path) -> Path:
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT start_ms,end_ms,original_text,translated_text FROM transcript_cues "
                "WHERE project_id=? ORDER BY cue_index", (project["id"],),
            ).fetchall()
        subtitle_dir = output / "subtitles"
        original = [(r["start_ms"], r["end_ms"], r["original_text"]) for r in rows]
        write_srt(subtitle_dir / "original.srt", original)
        write_vtt(subtitle_dir / "original.vtt", original)
        if bool(project["translate_enabled"]):
            if not all(r["translated_text"] for r in rows):
                raise RuntimeError("Bản dịch chưa đầy đủ nên chưa thể tạo phụ đề")
            target = [(r["start_ms"], r["end_ms"], r["translated_text"]) for r in rows]
            code = project["target_language"] or "vi"
            write_srt(subtitle_dir / f"translated.{code}.srt", target)
            write_vtt(subtitle_dir / f"translated.{code}.vtt", target)
        return subtitle_dir

    def _mark_step(self, project_id: int, step: str, status: str, error: str | None = None) -> None:
        with self.database.connect() as connection:
            connection.execute(
                "UPDATE pipeline_steps SET status=?, error_message=?, "
                "started_at=CASE WHEN ?='processing' THEN CURRENT_TIMESTAMP ELSE started_at END "
                "WHERE project_id=? AND step_name=?",
                (status, error, status, project_id, step),
            )

    @staticmethod
    def _progress(next_step: str) -> float:
        return {"transcribe": 15, "translate": 30, "build_subtitles": 45, "plan_segments": 55}[next_step]
