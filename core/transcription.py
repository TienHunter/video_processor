from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class TranscriptCue:
    start_ms: int
    end_ms: int
    text: str
    confidence: float | None = None


@dataclass(frozen=True)
class Transcript:
    language: str | None
    cues: tuple[TranscriptCue, ...]


class Transcriber(Protocol):
    def transcribe(self, audio_path: Path, language: str | None = None) -> Transcript: ...


class FasterWhisperTranscriber:
    def __init__(self, model_name: str, device: str, compute_type: str, model_dir: Path):
        self.model_name = model_name
        self.device = device
        self.compute_type = compute_type
        self.model_dir = model_dir
        self._model = None

    def _load_model(self):
        if self._model is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:
                raise RuntimeError("Thiếu faster-whisper; hãy chạy pip install -r requirements.txt") from exc
            self.model_dir.mkdir(parents=True, exist_ok=True)
            self._model = WhisperModel(
                self.model_name, device=self.device, compute_type=self.compute_type,
                download_root=str(self.model_dir),
            )
        return self._model

    def transcribe(self, audio_path: Path, language: str | None = None) -> Transcript:
        segments, info = self._load_model().transcribe(
            str(audio_path), language=None if language in (None, "", "auto") else language,
            beam_size=5, vad_filter=True,
        )
        cues = []
        for segment in segments:
            text = segment.text.strip()
            if not text:
                continue
            probability = min(1.0, max(0.0, math.exp(float(segment.avg_logprob))))
            cues.append(TranscriptCue(
                start_ms=max(0, round(segment.start * 1000)),
                end_ms=max(0, round(segment.end * 1000)),
                text=text, confidence=probability,
            ))
        return Transcript(getattr(info, "language", None), tuple(cues))
