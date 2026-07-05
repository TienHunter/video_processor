from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class SegmentPlan:
    index: int
    start_ms: int
    end_ms: int


def fixed_segments(duration_ms: int, target_seconds: int, split_enabled: bool = True) -> list[SegmentPlan]:
    if duration_ms <= 0:
        raise ValueError("Duration phải lớn hơn 0")
    if not split_enabled:
        return [SegmentPlan(0, 0, duration_ms)]
    target_ms = max(1, target_seconds) * 1000
    plans = []
    start = 0
    while start < duration_ms:
        end = min(duration_ms, start + target_ms)
        plans.append(SegmentPlan(len(plans), start, end))
        start = end
    return plans


def smart_segments(
    duration_ms: int, cue_end_times: Iterable[int], target_seconds: int,
    minimum_seconds: int, maximum_seconds: int,
) -> list[SegmentPlan]:
    target = max(1, target_seconds) * 1000
    minimum = max(1, minimum_seconds) * 1000
    maximum = max(minimum, maximum_seconds * 1000)
    boundaries = sorted({value for value in cue_end_times if 0 < value < duration_ms})
    plans: list[SegmentPlan] = []
    start = 0
    while start < duration_ms:
        remaining = duration_ms - start
        if remaining <= maximum:
            end = duration_ms
        else:
            candidates = [b for b in boundaries if start + minimum <= b <= start + maximum]
            end = min(candidates, key=lambda value: abs(value - (start + target))) if candidates else min(
                duration_ms, start + target,
            )
        if end <= start:
            end = min(duration_ms, start + target)
        plans.append(SegmentPlan(len(plans), start, end))
        start = end
    return plans
