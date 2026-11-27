"""Daily agenda rules (spec section 5). Pure functions, no network.

Priorities:
  1 - tests in weak subjects (nearest first)
  2 - fresh bad grades in any subject (newest first)
  3 - learning ahead in weak subjects
  4 - topics the child brought
Started topic folders keep their place; finished or dropped ones remove items.
"""

from __future__ import annotations

from datetime import date, timedelta

from edupage_mcp.config import AgendaConfig
from edupage_mcp.grades import subject_averages
from edupage_mcp.models import (
    Agenda,
    AgendaItem,
    Exam,
    Grade,
    Homework,
    HomeworkTopic,
    TopicFolder,
)

_EXAM_EVENT = "edupage:exam:"
_PRIORITY_BY_PREFIX = (
    ("edupage:exam:", 1),
    ("edupage:grade:", 2),
    ("edupage:homework:", 3),
    ("edupage:weak:", 3),
)
_HOMEWORK_LOOKBACK_DAYS = 7


def _exam_items(exams: list[Exam], weak: set[str], cfg: AgendaConfig, today: date) -> list[AgendaItem]:
    last = today + timedelta(days=cfg.exam_lookahead_days)
    groups: dict[tuple[str, date], list[Exam]] = {}
    for ex in exams:
        if ex.subject in weak and today <= ex.date <= last:
            groups.setdefault((ex.subject, ex.date), []).append(ex)
    items = []
    for (subject, when), group in sorted(groups.items(), key=lambda kv: kv[0][1]):
        main = next((e for e in group if e.source.startswith(_EXAM_EVENT)), group[0])
        sources = tuple(dict.fromkeys(e.source for e in group))
        items.append(AgendaItem(1, "exam", subject, main.title, when, sources, "new", None))
    return items


def _bad_grade_items(grades: list[Grade], cfg: AgendaConfig, today: date) -> list[AgendaItem]:
    first = today - timedelta(days=cfg.bad_grade_window_days)
    fresh = sorted((g for g in grades if g.bad and g.date >= first), key=lambda g: g.date, reverse=True)
    return [
        AgendaItem(2, "bad_grade", g.subject, g.title, g.date, (f"edupage:grade:{g.id}",), "new", None)
        for g in fresh
    ]


def _ahead_items(
    homework: list[Homework],
    weak_names: dict[str, str],
    taken: set[str],
    cfg: AgendaConfig,
    today: date,
) -> list[AgendaItem]:
    """One item per weak subject and ISO week, so last week's folder does not hide it.

    Homework topics that already have a topic folder (any status) are left out:
    a started one shows up as its own in_progress item, a finished one is done.
    """
    first = today - timedelta(days=_HOMEWORK_LOOKBACK_DAYS)
    last = today + timedelta(days=cfg.ahead_lookahead_days)
    year, week, _ = today.isocalendar()
    items = []
    for subject, name in weak_names.items():
        topics: dict[str, HomeworkTopic] = {}
        for h in homework:
            in_window = first <= h.due <= last if h.due else h.assigned >= first
            if h.subject == subject and h.topic and in_window and h.source not in taken:
                topics.setdefault(h.topic, HomeworkTopic(h.source, h.topic))
        items.append(
            AgendaItem(
                3, "ahead_weak_subject", subject, f"{name}: опережение", None,
                (f"edupage:weak:{subject}:{year}-W{week:02d}",), "new", None,
                homework_topics=tuple(topics.values()),
            )
        )
    return items


def _orphan_priority(sources: tuple[str, ...]) -> int:
    for prefix, priority in _PRIORITY_BY_PREFIX:
        if sources[0].startswith(prefix):
            return priority
    return 4


def build_agenda(
    grades: list[Grade],
    exams: list[Exam],
    homework: list[Homework],
    topics: list[TopicFolder],
    names: dict[str, str],
    cfg: AgendaConfig,
    today: date,
) -> Agenda:
    averages = subject_averages(grades, names, cfg)
    weak_names = {a.subject: a.name for a in averages if a.weak}

    candidates = (
        _exam_items(exams, set(weak_names), cfg, today)
        + _bad_grade_items(grades, cfg, today)
        + _ahead_items(homework, weak_names, {s for t in topics for s in t.sources}, cfg, today)
    )

    used: set[str] = set()
    items: list[AgendaItem] = []
    for item in candidates:
        matching = [t for t in topics if set(t.sources) & set(item.sources)]
        used.update(t.path for t in matching)
        started = next((t for t in matching if t.status == "in_progress"), None)
        if started:
            items.append(_with_folder(item, started.path))
        elif not matching:
            items.append(item)
        # only finished/dropped folders match -> the item is closed

    for t in topics:
        if t.status != "in_progress" or t.path in used:
            continue
        items.append(
            AgendaItem(
                _orphan_priority(t.sources), "in_progress", t.subject, t.path.rsplit("/", 1)[-1],
                t.deadline, t.sources, "in_progress", t.path,
            )
        )

    order = {id(item): n for n, item in enumerate(items)}
    items.sort(key=lambda i: (i.priority, order[id(i)]))
    return Agenda(today=today, items=_one_item_per_folder(items), averages=averages)


def _one_item_per_folder(items: list[AgendaItem]) -> list[AgendaItem]:
    """A folder covering several items (a test and a bad grade on one topic) is
    shown once, at its most urgent item, with all sources."""
    result: list[AgendaItem] = []
    by_folder: dict[str, int] = {}
    for item in items:
        if item.folder is None:
            result.append(item)
        elif item.folder not in by_folder:
            by_folder[item.folder] = len(result)
            result.append(item)
        else:
            n = by_folder[item.folder]
            first = result[n]
            sources = tuple(dict.fromkeys(first.sources + item.sources))
            result[n] = AgendaItem(
                first.priority, first.kind, first.subject, first.topic, first.date, sources,
                first.state, first.folder, first.homework_topics,
            )
    return result


def _with_folder(item: AgendaItem, path: str) -> AgendaItem:
    return AgendaItem(
        item.priority, item.kind, item.subject, item.topic, item.date, item.sources,
        "in_progress", path, item.homework_topics,
    )
