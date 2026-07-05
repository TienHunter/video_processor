from __future__ import annotations

import json
import logging
from pathlib import Path

from config import Settings
from core.renderer import FFmpegRenderer
from core.segmenter import fixed_segments, smart_segments
from core.subtitles import write_srt
from core.worker import WorkerState
from db import Database


LOGGER = logging.getLogger(__name__)
PHASE3_STEPS = ("plan_segments", "cut", "render", "finalize")
NEXT_STEP = {"plan_segments": "cut", "cut": "render", "render": "finalize"}


class Phase3Executor:
    def __init__(self, database: Database, settings: Settings):
        self.database = database
        self.settings = settings
        self.worker = WorkerState(database)
        self.renderer = FFmpegRenderer(settings.ffmpeg_path)
        self.last_error: str | None = None

    def process_next(self) -> bool:
        self.last_error = None
        project = self.worker.claim_next(PHASE3_STEPS)
        if project is None:
            return False
        project_id = int(project["id"])
        step = str(project["current_step"])
        try:
            self._mark_step(project_id, step, "processing")
            artifact = self._run_step(project, step)
            with self.database.connect() as connection:
                connection.execute(
                    "UPDATE pipeline_steps SET status='completed',progress_percent=100,artifact_path=?,"
                    "error_message=NULL,completed_at=CURRENT_TIMESTAMP WHERE project_id=? AND step_name=?",
                    (str(artifact) if artifact else None, project_id, step),
                )
                if step == "finalize":
                    connection.execute(
                        "UPDATE processing_projects SET status='completed',progress_percent=100,"
                        "error_message=NULL,retry_count=0,next_attempt_at=NULL,completed_at=CURRENT_TIMESTAMP,"
                        "updated_at=CURRENT_TIMESTAMP WHERE id=?", (project_id,),
                    )
                else:
                    next_step = NEXT_STEP[step]
                    connection.execute(
                        "UPDATE processing_projects SET status='queued',current_step=?,progress_percent=?,"
                        "error_message=NULL,retry_count=0,next_attempt_at=NULL,updated_at=CURRENT_TIMESTAMP "
                        "WHERE id=?", (next_step, self._progress(next_step), project_id),
                    )
            return True
        except Exception as exc:
            self.last_error = str(exc)
            LOGGER.exception("Lỗi Giai đoạn 3, project=%s step=%s", project_id, step)
            self._mark_step(project_id, step, "failed", str(exc))
            self.worker.record_failure(
                project_id, str(exc), self.settings.max_step_retries,
                self.settings.retry_base_seconds,
            )
            return True

    def _run_step(self, project, step: str) -> Path | None:
        if step == "plan_segments":
            return self._plan(project)
        if step == "cut":
            return self._cut(project)
        if step == "render":
            return self._render(project)
        if step == "finalize":
            return self._finalize(project)
        raise ValueError(f"Bước không hỗ trợ: {step}")

    def _plan(self, project) -> Path:
        project_id = int(project["id"])
        duration = int(project["duration_ms"] or 0)
        if duration <= 0:
            raise RuntimeError("Video chưa có duration hợp lệ")
        if not bool(project["split_enabled"]):
            plans = fixed_segments(duration, int(project["segment_target_seconds"]), False)
        elif project["cut_mode"] == "smart":
            with self.database.connect() as connection:
                ends = [row[0] for row in connection.execute(
                    "SELECT end_ms FROM transcript_cues WHERE project_id=? ORDER BY cue_index",
                    (project_id,),
                )]
            target = int(project["segment_target_seconds"])
            plans = smart_segments(duration, ends, target, max(1, target // 2), target * 2)
        else:
            plans = fixed_segments(duration, int(project["segment_target_seconds"]), True)
        with self.database.connect() as connection:
            connection.execute("DELETE FROM video_segments WHERE project_id=?", (project_id,))
            connection.executemany(
                "INSERT INTO video_segments(project_id,segment_index,start_ms,end_ms,status) "
                "VALUES (?,?,?,?, 'pending')",
                [(project_id, plan.index, plan.start_ms, plan.end_ms) for plan in plans],
            )
        path = Path(project["output_dir"]) / "segments.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps([plan.__dict__ for plan in plans], indent=2), encoding="utf-8")
        return path

    def _cut(self, project) -> Path:
        project_id = int(project["id"])
        output = Path(project["output_dir"]) / "segments"
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM video_segments WHERE project_id=? ORDER BY segment_index",
                (project_id,),
            ).fetchall()
        if not rows:
            raise RuntimeError("Chưa có kế hoạch cắt video")
        for row in rows:
            name = self._segment_name(row)
            path = self.renderer.cut(
                Path(project["source_path"]), output / name, row["start_ms"], row["end_ms"],
            )
            with self.database.connect() as connection:
                connection.execute(
                    "UPDATE video_segments SET status='cut',raw_path=?,error_message=NULL WHERE id=?",
                    (str(path), row["id"]),
                )
        return output

    def _render(self, project) -> Path:
        project_id = int(project["id"])
        output = Path(project["output_dir"])
        rendered_dir = output / "rendered"
        sidecar_dir = output / "segment_subtitles"
        with self.database.connect() as connection:
            segments = connection.execute(
                "SELECT * FROM video_segments WHERE project_id=? ORDER BY segment_index",
                (project_id,),
            ).fetchall()
            cues = connection.execute(
                "SELECT * FROM transcript_cues WHERE project_id=? ORDER BY cue_index",
                (project_id,),
            ).fetchall()
        if not bool(project["subtitle_enabled"]):
            with self.database.connect() as connection:
                connection.executemany(
                    "UPDATE video_segments SET status='completed',rendered_path=raw_path,"
                    "error_message=NULL WHERE id=?",
                    [(segment["id"],) for segment in segments],
                )
            return output / "segments"
        for segment in segments:
            adjusted = []
            for cue in cues:
                if cue["end_ms"] <= segment["start_ms"] or cue["start_ms"] >= segment["end_ms"]:
                    continue
                text = cue["translated_text"] if project["translate_enabled"] else cue["original_text"]
                adjusted.append((
                    max(cue["start_ms"], segment["start_ms"]) - segment["start_ms"],
                    min(cue["end_ms"], segment["end_ms"]) - segment["start_ms"], text,
                ))
            subtitle = write_srt(sidecar_dir / f"{segment['segment_index'] + 1:03}.srt", adjusted)
            raw = Path(segment["raw_path"])
            if project["subtitle_mode"] in ("burn_in", "both"):
                destination = rendered_dir / f"{segment['segment_index'] + 1:03}_subtitled.mp4"
                rendered = self.renderer.burn_subtitles(raw, subtitle, destination)
            else:
                rendered = raw
            with self.database.connect() as connection:
                connection.execute(
                    "UPDATE video_segments SET status='completed',rendered_path=?,error_message=NULL WHERE id=?",
                    (str(rendered), segment["id"]),
                )
        return rendered_dir if project["subtitle_mode"] in ("burn_in", "both") else sidecar_dir

    def _finalize(self, project) -> Path:
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT segment_index,start_ms,end_ms,raw_path,rendered_path,status FROM video_segments "
                "WHERE project_id=? ORDER BY segment_index", (project["id"],),
            ).fetchall()
        if not rows or any(row["status"] != "completed" for row in rows):
            raise RuntimeError("Một hoặc nhiều đoạn video chưa hoàn thành")
        path = Path(project["output_dir"]) / "manifest.json"
        payload = {"project_id": project["id"], "segments": [dict(row) for row in rows]}
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def _mark_step(self, project_id: int, step: str, status: str, error: str | None = None) -> None:
        with self.database.connect() as connection:
            connection.execute(
                "UPDATE pipeline_steps SET status=?,error_message=?,started_at=CASE WHEN ?='processing' "
                "THEN CURRENT_TIMESTAMP ELSE started_at END WHERE project_id=? AND step_name=?",
                (status, error, status, project_id, step),
            )

    @staticmethod
    def _segment_name(row) -> str:
        def stamp(ms: int) -> str:
            seconds = ms // 1000
            return f"{seconds // 3600:02}-{seconds % 3600 // 60:02}-{seconds % 60:02}"
        return f"{row['segment_index'] + 1:03}_{stamp(row['start_ms'])}_{stamp(row['end_ms'])}.mp4"

    @staticmethod
    def _progress(next_step: str) -> float:
        return {"cut": 65, "render": 80, "finalize": 95}[next_step]
