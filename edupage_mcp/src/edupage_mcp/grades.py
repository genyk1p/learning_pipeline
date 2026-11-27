"""Czech grade parsing (1 best, 5 worst) and weighted subject averages."""

from __future__ import annotations

import re
from collections import defaultdict

from edupage_mcp.config import AgendaConfig
from edupage_mcp.models import Grade, SubjectAverage

_SIGNED = re.compile(r"^([+-]?)([1-5])([+-]?)$")
_BETWEEN = re.compile(r"^([1-5])/([1-5])$")

RawGrade = str | float | int | None


def _text(raw: RawGrade) -> str | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return str(int(raw)) if float(raw).is_integer() else None
    return raw.strip()


def grade_value(raw: RawGrade) -> float | None:
    """Numeric value for averages: x/y -> mean, '-' -> +0.5, '+' -> -0.5, clamp [1, 5]."""
    s = _text(raw)
    if s is None:
        return None
    if m := _BETWEEN.match(s):
        return (int(m[1]) + int(m[2])) / 2
    if m := _SIGNED.match(s):
        if m[1] and m[3]:
            return None
        sign = m[1] or m[3]
        shift = 0.5 if sign == "-" else -0.5 if sign == "+" else 0.0
        return min(5.0, max(1.0, int(m[2]) + shift))
    return None


def is_bad(raw: RawGrade, bad_min: int) -> bool:
    """Bad by the bare digit ('3+' is bad, '2-' is not); 'x/y' by the worse digit."""
    s = _text(raw)
    if s is None:
        return False
    if m := _BETWEEN.match(s):
        return max(int(m[1]), int(m[2])) >= bad_min
    if (m := _SIGNED.match(s)) and not (m[1] and m[3]):
        return int(m[2]) >= bad_min
    return False


def subject_averages(
    grades: list[Grade], names: dict[str, str], cfg: AgendaConfig
) -> list[SubjectAverage]:
    total: dict[str, float] = defaultdict(float)
    weight: dict[str, float] = defaultdict(float)
    count: dict[str, int] = defaultdict(int)
    subjects: list[str] = []
    for gr in grades:
        if gr.subject not in count:
            subjects.append(gr.subject)
            count[gr.subject] = 0
        if gr.value is None or gr.weight <= 0:
            continue
        total[gr.subject] += gr.value * gr.weight
        weight[gr.subject] += gr.weight
        count[gr.subject] += 1

    result = []
    for s in subjects:
        avg = total[s] / weight[s] if weight[s] else None
        weak = (
            avg is not None
            and count[s] >= cfg.min_grades_for_weak
            and avg > cfg.weak_average_threshold
        )
        result.append(SubjectAverage(s, names.get(s, s), avg, count[s], weak))
    result.sort(key=lambda a: (a.average is None, -(a.average or 0)))
    return result
