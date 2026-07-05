from __future__ import annotations

import unittest

from core.segmenter import fixed_segments, smart_segments


class SegmenterTests(unittest.TestCase):
    def test_fixed_uses_configured_seconds_and_keeps_remainder(self):
        plans = fixed_segments(65_500, 30)
        self.assertEqual(
            [(0, 30_000), (30_000, 60_000), (60_000, 65_500)],
            [(p.start_ms, p.end_ms) for p in plans],
        )

    def test_no_split_creates_one_segment(self):
        plans = fixed_segments(65_500, 30, False)
        self.assertEqual([(0, 65_500)], [(p.start_ms, p.end_ms) for p in plans])

    def test_smart_prefers_nearby_cue_end(self):
        plans = smart_segments(100_000, [27_000, 33_000, 61_000], 30, 15, 45)
        self.assertEqual(27_000, plans[0].end_ms)
        self.assertEqual(61_000, plans[1].end_ms)
        self.assertEqual(100_000, plans[-1].end_ms)
