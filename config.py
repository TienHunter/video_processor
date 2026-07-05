from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path


APP_NAME = "VideoProcessor"


def runtime_dir() -> Path:
    override = os.environ.get("VIDEO_PROCESSOR_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return base / APP_NAME


def _read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def update_runtime_env(updates: dict[str, str], path: Path | None = None) -> Path:
    """Cập nhật cấu hình runtime theo kiểu atomic và giữ lại khóa chưa biết."""
    destination = path or runtime_dir() / ".env"
    values = _read_env(destination)
    values.update({key: str(value) for key, value in updates.items()})
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(
        "\n".join(f"{key}={value}" for key, value in values.items()) + "\n",
        encoding="utf-8",
    )
    temporary.replace(destination)
    return destination


def _bool(value: str, default: bool) -> bool:
    if not value:
        return default
    return value.lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    database_path: Path
    log_dir: Path
    input_dirs: tuple[Path, ...]
    output_dir: Path
    auto_process: bool = True
    scan_interval_seconds: int = 15
    file_stable_seconds: int = 30
    supported_extensions: tuple[str, ...] = (".mp4", ".mkv", ".webm", ".mov")
    source_language: str = "auto"
    target_language: str = "vi"
    subtitle_enabled: bool = True
    translate_enabled: bool = True
    split_enabled: bool = True
    segment_target_seconds: int = 60
    subtitle_mode: str = "both"
    max_step_retries: int = 3
    retry_base_seconds: int = 30
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    whisper_model: str = "small"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    translation_provider: str = "none"
    translation_api_key: str = ""
    translation_batch_size: int = 50
    log_level: str = "INFO"

    @classmethod
    def load(cls, env_path: Path | None = None) -> "Settings":
        data = runtime_dir()
        file_values = _read_env(env_path or data / ".env")

        def get(key: str, default: str) -> str:
            return os.environ.get(key, file_values.get(key, default))

        inputs = tuple(
            Path(item.strip()).expanduser().resolve()
            for item in get("INPUT_DIRS", "").split(";")
            if item.strip()
        )
        output = Path(get("OUTPUT_DIR", str(data / "output"))).expanduser().resolve()
        extensions = tuple(
            ext.strip().lower() if ext.strip().startswith(".") else f".{ext.strip().lower()}"
            for ext in get("SUPPORTED_EXTENSIONS", ".mp4,.mkv,.webm,.mov").split(",")
            if ext.strip()
        )
        return cls(
            data_dir=data,
            database_path=data / "video_processor.db",
            log_dir=data / "logs",
            input_dirs=inputs,
            output_dir=output,
            auto_process=_bool(get("AUTO_PROCESS_NEW_FILES", "true"), True),
            scan_interval_seconds=max(1, int(get("SCAN_INTERVAL_SECONDS", "15"))),
            file_stable_seconds=max(0, int(get("FILE_STABLE_SECONDS", "30"))),
            supported_extensions=extensions,
            source_language=get("SOURCE_LANGUAGE", "auto"),
            target_language=get("TARGET_LANGUAGE", "vi"),
            subtitle_enabled=_bool(get("SUBTITLE_ENABLED", "true"), True),
            translate_enabled=_bool(get("TRANSLATE_ENABLED", "true"), True),
            split_enabled=_bool(get("SPLIT_ENABLED", "true"), True),
            segment_target_seconds=max(1, int(get("SEGMENT_TARGET_SECONDS", "60"))),
            subtitle_mode=get("SUBTITLE_MODE", "both"),
            max_step_retries=max(0, int(get("MAX_STEP_RETRIES", "3"))),
            retry_base_seconds=max(1, int(get("RETRY_BASE_SECONDS", "30"))),
            ffmpeg_path=resolve_media_binary("ffmpeg", get("FFMPEG_PATH", "")),
            ffprobe_path=resolve_media_binary("ffprobe", get("FFPROBE_PATH", "")),
            whisper_model=get("WHISPER_MODEL", "small"),
            whisper_device=get("WHISPER_DEVICE", "cpu"),
            whisper_compute_type=get("WHISPER_COMPUTE_TYPE", "int8"),
            translation_provider=get("TRANSLATION_PROVIDER", "none").lower(),
            translation_api_key=get("TRANSLATION_API_KEY", ""),
            translation_batch_size=max(1, int(get("TRANSLATION_BATCH_SIZE", "50"))),
            log_level=get("LOG_LEVEL", "INFO").upper(),
        )

    def ensure_runtime_dirs(self) -> None:
        for path in (self.data_dir, self.log_dir, self.data_dir / "cache", self.data_dir / "models"):
            path.mkdir(parents=True, exist_ok=True)


def application_dir() -> Path:
    if getattr(sys, "frozen", False):
        # PyInstaller one-directory đặt data/binary bundle trong _internal và
        # cung cấp đường dẫn đó qua sys._MEIPASS.
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


def resolve_media_binary(name: str, configured: str = "") -> str:
    """Ưu tiên binary bundle, rồi override của người dùng, cuối cùng mới dùng PATH."""
    executable = f"{name}.exe" if os.name == "nt" else name
    bundled = application_dir() / "tools" / "ffmpeg" / "bin" / executable
    if bundled.is_file():
        return str(bundled)
    if configured:
        candidate = Path(configured).expanduser()
        if candidate.is_dir():
            candidate = candidate / executable
        if candidate.is_file():
            return str(candidate.resolve())
        return configured
    discovered = shutil.which(name)
    return discovered or name
