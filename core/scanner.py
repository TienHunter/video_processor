from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from config import Settings
from core.media_probe import FFprobe, ProbeError
from core.project_service import CreateResult, ProjectService, make_source_key


LOGGER = logging.getLogger(__name__)
TEMP_SUFFIXES = (".part", ".ytdl", ".tmp")


@dataclass
class Observation:
    size: int
    mtime: float
    unchanged_since: float
    samples: int = 1


class Scanner:
    def __init__(
        self, settings: Settings, projects: ProjectService, probe: FFprobe,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.settings = settings
        self.projects = projects
        self.probe = probe
        self.clock = clock
        self._observations: dict[Path, Observation] = {}

    def _candidates(self):
        for root in self.settings.input_dirs:
            if not root.exists():
                LOGGER.warning("Thư mục đầu vào không tồn tại: %s", root)
                continue
            for path in root.rglob("*"):
                if path.is_file() and path.suffix.lower() in self.settings.supported_extensions:
                    if not path.name.lower().endswith(TEMP_SUFFIXES):
                        yield path.resolve()

    def scan_once(self) -> list[CreateResult]:
        now = self.clock()
        seen: set[Path] = set()
        results: list[CreateResult] = []
        for path in self._candidates():
            seen.add(path)
            try:
                stat = path.stat()
            except OSError:
                continue
            previous = self._observations.get(path)
            if previous is None or (previous.size, previous.mtime) != (stat.st_size, stat.st_mtime):
                self._observations[path] = Observation(stat.st_size, stat.st_mtime, now)
                continue
            previous.samples += 1
            if previous.samples < 2 or now - previous.unchanged_since < self.settings.file_stable_seconds:
                continue
            source_key = make_source_key(path, stat.st_size, stat.st_mtime)
            with self.projects.database.connect() as connection:
                exists = connection.execute(
                    "SELECT 1 FROM processing_projects WHERE source_key = ?", (source_key,)
                ).fetchone()
            if exists:
                self._observations.pop(path, None)
                continue
            try:
                metadata = self.probe.probe(path)
                results.append(self.projects.create_from_file(path, metadata))
                self._observations.pop(path, None)
            except (ProbeError, OSError) as exc:
                LOGGER.warning("Bỏ qua file chưa đọc được %s: %s", path, exc)
        for stale in set(self._observations) - seen:
            self._observations.pop(stale, None)
        return results

