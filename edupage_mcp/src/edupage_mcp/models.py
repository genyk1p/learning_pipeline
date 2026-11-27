"""Data types shared by the agenda modules. No network, no I/O."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Literal

TopicStatus = Literal["in_progress", "done", "dropped"]
ItemKind = Literal["exam", "bad_grade", "ahead_weak_subject", "in_progress"]
ItemState = Literal["new", "in_progress"]


@dataclass(frozen=True)
class Grade:
    id: str
    subject: str
    title: str
    raw: str
    value: float | None  # numeric value for averages; None = not counted
    bad: bool
    weight: float
    date: date


@dataclass(frozen=True)
class Exam:
    source: str  # edupage:exam:<id> or edupage:homework:<id>
    subject: str
    title: str
    date: date


@dataclass(frozen=True)
class Homework:
    source: str  # edupage:homework:<id>
    subject: str
    text: str
    due: date | None
    assigned: date
    topic: str | None  # None = only a reference to exercises, no topic


@dataclass(frozen=True)
class SubjectAverage:
    subject: str
    name: str
    average: float | None
    count: int
    weak: bool


@dataclass(frozen=True)
class TopicFolder:
    path: str  # POSIX path relative to project root, e.g. workspace/2026-11-27_x
    sources: tuple[str, ...]
    subject: str | None
    deadline: date | None
    status: TopicStatus


@dataclass(frozen=True)
class HomeworkTopic:
    source: str  # edupage:homework:<id>
    topic: str


@dataclass(frozen=True)
class AgendaItem:
    priority: int
    kind: ItemKind
    subject: str | None
    topic: str
    date: date | None
    sources: tuple[str, ...]
    state: ItemState
    folder: str | None
    homework_topics: tuple[HomeworkTopic, ...] = ()


def _jsonable(value: Any) -> Any:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    return value


@dataclass
class Agenda:
    today: date
    items: list[AgendaItem] = field(default_factory=list)
    averages: list[SubjectAverage] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(
            {
                "today": self.today,
                "items": [asdict(i) for i in self.items],
                "averages": [asdict(a) for a in self.averages],
            }
        )
