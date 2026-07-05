from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from config import Settings
from core.media_probe import MediaMetadata
from db import Database


PIPELINE_STEPS = (
    "probe", "extract_audio", "transcribe", "translate", "build_subtitles",
    "plan_segments", "cut", "render", "finalize",
)
VIDEO_ID_PATTERNS = (
    re.compile(r"^([A-Za-z0-9_-]{11})$"),
    re.compile(r"\[([A-Za-z0-9_-]{11})\]$"),
)


def make_source_key(path: Path, size: int, mtime: float) -> str:
    normalized = str(path.resolve()).casefold()
    return hashlib.sha256(f"{normalized}|{size}|{mtime:.9f}".encode("utf-8")).hexdigest()


def parse_video_id(path: Path) -> str | None:
    for pattern in VIDEO_ID_PATTERNS:
        match = pattern.search(path.stem)
        if match:
            return match.group(1)
    return None


@dataclass(frozen=True)
class CreateResult:
    project_id: int
    created: bool


class ProjectService:
    def __init__(self, database: Database, settings: Settings):
        self.database = database
        self.settings = settings

    def create_from_file(self, path: Path, metadata: MediaMetadata) -> CreateResult:
        path = path.resolve()
        stat = path.stat()
        source_key = make_source_key(path, stat.st_size, stat.st_mtime)
        video_id = parse_video_id(path)
        channel_id = path.parent.name or None
        output_identity = video_id or source_key[:12]
        output_dir = self.settings.output_dir / (channel_id or "unknown") / output_identity
        try:
            with self.database.connect() as connection:
                cursor = connection.execute(
                    """
                    INSERT INTO processing_projects (
                        source_key, youtube_video_id, channel_id, title, source_path,
                        source_size, source_mtime, duration_ms, source_language,
                        target_language, subtitle_enabled, translate_enabled, split_enabled,
                        segment_target_seconds, cut_mode, subtitle_mode, output_dir,
                        current_step
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        source_key, video_id, channel_id, path.stem, str(path), stat.st_size,
                        stat.st_mtime, metadata.duration_ms, self.settings.source_language,
                        self.settings.target_language, int(self.settings.subtitle_enabled),
                        int(self.settings.translate_enabled and self.settings.subtitle_enabled),
                        int(self.settings.split_enabled), self.settings.segment_target_seconds,
                        "fixed" if self.settings.split_enabled else "none",
                        self.settings.subtitle_mode, str(output_dir),
                        "extract_audio" if self.settings.subtitle_enabled else "plan_segments",
                    ),
                )
                project_id = int(cursor.lastrowid)
                connection.executemany(
                    "INSERT INTO pipeline_steps(project_id, step_name, status, progress_percent, completed_at) "
                    "VALUES (?, ?, ?, ?, CASE WHEN ? = 'completed' THEN CURRENT_TIMESTAMP END)",
                    [
                        (project_id, step,
                         "completed" if step == "probe" or (
                             not self.settings.subtitle_enabled and step in {
                                 "extract_audio", "transcribe", "translate", "build_subtitles"
                             }
                         ) else "pending",
                         100 if step == "probe" or (
                             not self.settings.subtitle_enabled and step in {
                                 "extract_audio", "transcribe", "translate", "build_subtitles"
                             }
                         ) else 0,
                         "completed" if step == "probe" or (
                             not self.settings.subtitle_enabled and step in {
                                 "extract_audio", "transcribe", "translate", "build_subtitles"
                             }
                         ) else "pending")
                        for step in PIPELINE_STEPS
                    ],
                )
            return CreateResult(project_id, True)
        except sqlite3.IntegrityError:
            with self.database.connect() as connection:
                row = connection.execute(
                    "SELECT id FROM processing_projects WHERE source_key = ?", (source_key,)
                ).fetchone()
            if row is None:
                raise
            return CreateResult(int(row["id"]), False)
