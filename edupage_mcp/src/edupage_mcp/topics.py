"""State of topic folders in workspace/: what is started, finished or dropped.

The header of plan.md (lines before the first '## ') may carry:
  - Источник: edupage:grade:123 | edupage:exam:456 | child
  - Предмет: Čj
  - Срок: 2026-11-30
  - Статус: снята (2026-11-28, родитель)
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from edupage_mcp.models import TopicFolder, TopicStatus

_FIELD = re.compile(r"^\s*-\s*(Источник|Предмет|Срок|Статус)\s*:\s*(.*?)\s*$")
_CHECKBOX = re.compile(r"^\s*-\s*\[([ xX])\]")
# "## Прогресс"; older plans have it translated into the lesson language.
_PROGRESS = {"## Прогресс", "## Postup", "## Pokrok", "## Progress"}


def _parse(text: str) -> tuple[dict[str, str], list[bool]]:
    fields: dict[str, str] = {}
    checks: list[bool] = []
    section: str | None = None  # None = header
    for line in text.splitlines():
        if line.startswith("## "):
            section = line.strip()
            continue
        if section is None:
            if m := _FIELD.match(line):
                fields[m[1]] = m[2]
        elif section in _PROGRESS:
            if m := _CHECKBOX.match(line):
                checks.append(m[1] != " ")
    return fields, checks


def _deadline(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _status(fields: dict[str, str], checks: list[bool]) -> TopicStatus:
    if fields.get("Статус", "").lower().startswith("снята"):
        return "dropped"
    if checks and all(checks):
        return "done"
    return "in_progress"


def scan_topics(workspace: Path) -> list[TopicFolder]:
    if not workspace.is_dir():
        return []
    result = []
    for folder in sorted(p for p in workspace.iterdir() if p.is_dir()):
        plan = folder / "plan.md"
        if not plan.is_file():
            continue
        fields, checks = _parse(plan.read_text(encoding="utf-8-sig"))
        sources = tuple(s.strip() for s in fields.get("Источник", "").split("|") if s.strip())
        result.append(
            TopicFolder(
                path=f"{workspace.name}/{folder.name}",
                sources=sources or ("child",),
                subject=fields.get("Предмет") or None,
                deadline=_deadline(fields.get("Срок")),
                status=_status(fields, checks),
            )
        )
    return result
