from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Protocol, Sequence


class TranslationError(RuntimeError):
    pass


class Translator(Protocol):
    def translate(self, texts: Sequence[str], source: str | None, target: str) -> list[str]: ...


class GoogleV2Translator:
    ENDPOINT = "https://translation.googleapis.com/language/translate/v2"

    def __init__(self, api_key: str, batch_size: int = 50):
        if not api_key:
            raise TranslationError("TRANSLATION_API_KEY chưa được cấu hình")
        self.api_key = api_key
        self.batch_size = batch_size

    def translate(self, texts: Sequence[str], source: str | None, target: str) -> list[str]:
        translated: list[str] = []
        for offset in range(0, len(texts), self.batch_size):
            batch = texts[offset:offset + self.batch_size]
            payload: list[tuple[str, str]] = [("q", text) for text in batch]
            payload.extend((("target", target), ("format", "text"), ("key", self.api_key)))
            if source and source != "auto":
                payload.append(("source", source))
            request = urllib.request.Request(
                self.ENDPOINT, data=urllib.parse.urlencode(payload).encode("utf-8"), method="POST",
            )
            request.add_header("Content-Type", "application/x-www-form-urlencoded")
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    data = json.load(response)
            except Exception as exc:
                raise TranslationError(f"Google Translation lỗi: {exc}") from exc
            items = data.get("data", {}).get("translations", [])
            if len(items) != len(batch):
                raise TranslationError("Provider trả về số câu dịch không khớp")
            translated.extend(str(item["translatedText"]) for item in items)
        return translated


def build_translator(provider: str, api_key: str, batch_size: int) -> Translator:
    if provider == "google_v2":
        return GoogleV2Translator(api_key, batch_size)
    raise TranslationError(
        "Đã bật dịch nhưng TRANSLATION_PROVIDER chưa được cấu hình; hỗ trợ: google_v2"
    )
