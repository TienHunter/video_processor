from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from config import resolve_media_binary


class MediaBinaryResolutionTests(unittest.TestCase):
    def test_accepts_configured_directory(self):
        with tempfile.TemporaryDirectory() as temp, tempfile.TemporaryDirectory() as app_temp:
            executable = "ffprobe.exe"
            binary = Path(temp) / executable
            binary.write_bytes(b"binary")
            with patch("config.application_dir", return_value=Path(app_temp)):
                self.assertEqual(str(binary.resolve()), resolve_media_binary("ffprobe", temp))

    def test_prefers_bundled_binary(self):
        with tempfile.TemporaryDirectory() as temp:
            app_dir = Path(temp)
            binary = app_dir / "tools" / "ffmpeg" / "bin" / "ffprobe.exe"
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"binary")
            with patch("config.application_dir", return_value=app_dir):
                self.assertEqual(str(binary), resolve_media_binary("ffprobe", "C:/wrong/ffprobe.exe"))


if __name__ == "__main__":
    unittest.main()
