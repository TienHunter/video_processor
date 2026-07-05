from __future__ import annotations

import argparse
import logging
import sys
import time

from config import Settings
from core.media_probe import FFprobe
from core.phase2 import Phase2Executor
from core.phase3 import Phase3Executor
from core.project_service import ProjectService
from core.scanner import Scanner
from core.transcription import FasterWhisperTranscriber
from core.worker import WorkerState
from db import Database
from logging_setup import configure_logging


def build_services():
    settings = Settings.load()
    settings.ensure_runtime_dirs()
    configure_logging(settings.log_dir, settings.log_level)
    database = Database(settings.database_path)
    database.migrate()
    worker = WorkerState(database)
    recovered = worker.recover_interrupted()
    if recovered:
        logging.getLogger(__name__).info("Đã phục hồi %s project bị gián đoạn", recovered)
    scanner = Scanner(settings, ProjectService(database, settings), FFprobe(settings.ffprobe_path))
    transcriber = FasterWhisperTranscriber(
        settings.whisper_model, settings.whisper_device, settings.whisper_compute_type,
        settings.data_dir / "models",
    )
    phase2 = Phase2Executor(database, settings, transcriber)
    phase3 = Phase3Executor(database, settings)
    return settings, scanner, phase2, phase3


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Video Processor - nền tảng ingest")
    parser.add_argument("--scan-once", action="store_true", help="Quét thư mục một lần")
    parser.add_argument("--process-once", action="store_true", help="Chạy một bước xử lý đang chờ")
    parser.add_argument("--process-all", action="store_true", help="Xử lý đến khi hàng đợi trống")
    args = parser.parse_args()
    settings, scanner, phase2, phase3 = build_services()
    if not settings.input_dirs:
        parser.error("Chưa cấu hình INPUT_DIRS trong %LOCALAPPDATA%/VideoProcessor/.env")
    if args.scan_once:
        print(f"Đã tạo {len(scanner.scan_once())} project mới.")
        return 0
    if args.process_once:
        executor = phase2
        processed = phase2.process_next()
        if not processed:
            executor = phase3
            processed = phase3.process_next()
        if not processed:
            print("Không có bước xử lý đang chờ.")
            return 0
        if executor.last_error:
            print(f"Xử lý thất bại: {executor.last_error}", file=sys.stderr)
            return 1
        print("Đã xử lý một bước.")
        return 0
    if args.process_all:
        completed_steps = 0
        while True:
            executor = phase2
            processed = phase2.process_next()
            if not processed:
                executor = phase3
                processed = phase3.process_next()
            if not processed:
                print(f"Hàng đợi đã trống sau {completed_steps} bước.")
                return 0
            if executor.last_error:
                print(f"Xử lý thất bại: {executor.last_error}", file=sys.stderr)
                return 1
            completed_steps += 1
    while True:
        scanner.scan_once()
        if settings.auto_process:
            if not phase2.process_next():
                phase3.process_next()
        time.sleep(settings.scan_interval_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
