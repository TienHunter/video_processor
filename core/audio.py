from __future__ import annotations

import subprocess
from pathlib import Path


class AudioExtractionError(RuntimeError):
    pass


class AudioExtractor:
    def __init__(self, ffmpeg_path: str):
        self.ffmpeg_path = ffmpeg_path

    def extract(self, source: Path, destination: Path) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.is_file() and destination.stat().st_size > 44:
            return destination
        temporary = destination.with_suffix(".tmp.wav")
        command = [
            self.ffmpeg_path, "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(source), "-vn", "-ac", "1", "-ar", "16000",
            "-c:a", "pcm_s16le", str(temporary),
        ]
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode != 0 or not temporary.is_file():
            temporary.unlink(missing_ok=True)
            raise AudioExtractionError(result.stderr.strip() or "FFmpeg không tạo được audio")
        temporary.replace(destination)
        return destination
