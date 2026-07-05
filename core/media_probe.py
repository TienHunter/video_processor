from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path


class ProbeError(RuntimeError):
    pass


@dataclass(frozen=True)
class MediaMetadata:
    duration_ms: int
    has_video: bool
    has_audio: bool
    width: int | None = None
    height: int | None = None


class FFprobe:
    def __init__(self, executable: str = "ffprobe", timeout_seconds: int = 30):
        self.executable = executable
        self.timeout_seconds = timeout_seconds

    def probe(self, path: Path) -> MediaMetadata:
        command = [
            self.executable, "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,width,height", "-of", "json", str(path),
        ]
        try:
            result = subprocess.run(
                command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=self.timeout_seconds, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ProbeError(f"Không thể chạy FFprobe: {exc}") from exc
        if result.returncode != 0:
            raise ProbeError(result.stderr.strip() or "FFprobe không đọc được file")
        try:
            payload = json.loads(result.stdout)
            streams = payload.get("streams", [])
            video = next((item for item in streams if item.get("codec_type") == "video"), None)
            duration = float(payload.get("format", {}).get("duration", 0))
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            raise ProbeError("Dữ liệu FFprobe không hợp lệ") from exc
        if video is None or duration <= 0:
            raise ProbeError("File không có video hoặc duration hợp lệ")
        return MediaMetadata(
            duration_ms=round(duration * 1000), has_video=True,
            has_audio=any(item.get("codec_type") == "audio" for item in streams),
            width=video.get("width"), height=video.get("height"),
        )

