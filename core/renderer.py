from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


class RenderError(RuntimeError):
    pass


class FFmpegRenderer:
    def __init__(self, ffmpeg_path: str):
        self.ffmpeg_path = ffmpeg_path

    def cut(self, source: Path, destination: Path, start_ms: int, end_ms: int) -> Path:
        if self._valid(destination):
            return destination
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(".tmp.mp4")
        command = [
            self.ffmpeg_path, "-hide_banner", "-loglevel", "error", "-y",
            "-ss", f"{start_ms / 1000:.3f}", "-i", str(source),
            "-t", f"{(end_ms - start_ms) / 1000:.3f}",
            "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264",
            "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart", str(temporary),
        ]
        self._run(command, temporary)
        temporary.replace(destination)
        return destination

    def burn_subtitles(self, source: Path, subtitle: Path, destination: Path) -> Path:
        if self._valid(destination):
            return destination
        if not subtitle.is_file() or not subtitle.read_text(
            encoding="utf-8-sig", errors="replace"
        ).strip():
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            return destination
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(".tmp.mp4")
        escaped = str(subtitle.resolve()).replace("\\", "/")
        escaped = escaped.replace(":", r"\:").replace("'", r"\'").replace(",", r"\,")
        command = [
            self.ffmpeg_path, "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(source), "-vf", f"subtitles=filename='{escaped}'",
            "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264",
            "-preset", "veryfast", "-crf", "20", "-c:a", "copy",
            "-movflags", "+faststart", str(temporary),
        ]
        self._run(command, temporary)
        temporary.replace(destination)
        return destination

    @staticmethod
    def _valid(path: Path) -> bool:
        return path.is_file() and path.stat().st_size > 1024

    @staticmethod
    def _run(command: list[str], expected: Path) -> None:
        result = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode != 0 or not expected.is_file():
            expected.unlink(missing_ok=True)
            raise RenderError(result.stderr.strip() or "FFmpeg không tạo được video")
