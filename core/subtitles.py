from __future__ import annotations

from pathlib import Path
from typing import Iterable


def _stamp(milliseconds: int, separator: str = ",") -> str:
    milliseconds = max(0, milliseconds)
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, millis = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02}{separator}{millis:03}"


def write_srt(path: Path, cues: Iterable[tuple[int, int, str]]) -> Path:
    blocks = []
    for index, (start, end, text) in enumerate(cues, 1):
        blocks.append(f"{index}\n{_stamp(start)} --> {_stamp(end)}\n{text.strip()}\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(blocks), encoding="utf-8-sig")
    return path


def write_vtt(path: Path, cues: Iterable[tuple[int, int, str]]) -> Path:
    blocks = ["WEBVTT\n"]
    for start, end, text in cues:
        blocks.append(f"{_stamp(start, '.')} --> {_stamp(end, '.')}\n{text.strip()}\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(blocks), encoding="utf-8")
    return path
