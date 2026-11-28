from datetime import date
from pathlib import Path

import pytest

from edupage_mcp.topics import scan_topics

HEADER = """<!-- learning-pipeline: generated -->
# Činný a trpný rod

- Дата создания: 2026-11-27
- Язык: čeština
- Источник: edupage:grade:123 | edupage:exam:456
- Предмет: Čj
- Срок: 2026-11-30
- Где остановились: блок 2, пример 1
"""

PROGRESS = """
## Прогресс

{lines}

## Журнал

## Блок 1: Rod

- [ ] this checkbox is in material, not progress
"""


def make(ws: Path, name: str, header: str, progress_lines: str) -> Path:
    d = ws / name
    d.mkdir(parents=True)
    (d / "plan.md").write_text(header + PROGRESS.format(lines=progress_lines), encoding="utf-8")
    return d


def test_empty_workspace(tmp_path):
    ws = tmp_path / "workspace"
    ws.mkdir()
    (ws / "no-plan").mkdir()
    (ws / ".gitkeep").write_text("", encoding="utf-8")
    assert scan_topics(ws) == []


def test_missing_workspace(tmp_path):
    assert scan_topics(tmp_path / "workspace") == []


def test_sources_subject_deadline_parsed(tmp_path):
    ws = tmp_path / "workspace"
    make(ws, "2026-11-27_rod", HEADER, "- [x] Блок 1\n- [ ] Блок 2")
    [t] = scan_topics(ws)
    assert t.path == "workspace/2026-11-27_rod"
    assert t.sources == ("edupage:grade:123", "edupage:exam:456")
    assert t.subject == "Čj"
    assert t.deadline == date(2026, 11, 30)
    assert t.status == "in_progress"


def test_done_when_all_progress_checked(tmp_path):
    ws = tmp_path / "workspace"
    make(ws, "a", HEADER, "- [x] Блок 1\n- [X] Финальный блиц-тест (≥ 90 %)")
    assert scan_topics(ws)[0].status == "done"


def test_in_progress_when_no_checkboxes(tmp_path):
    ws = tmp_path / "workspace"
    make(ws, "a", HEADER, "")
    assert scan_topics(ws)[0].status == "in_progress"


def test_dropped_status(tmp_path):
    ws = tmp_path / "workspace"
    make(ws, "a", HEADER + "- Статус: снята (2026-11-28, родитель)\n", "- [x] Блок 1")
    assert scan_topics(ws)[0].status == "dropped"


def test_legacy_plan_without_header_is_child(tmp_path):
    ws = tmp_path / "workspace"
    make(ws, "old", "# Trojúhelníky\n\n- Дата создания: 2026-09-28\n", "- [ ] Блок 1")
    [t] = scan_topics(ws)
    assert t.sources == ("child",)
    assert t.subject is None and t.deadline is None


def test_checkbox_outside_progress_section_ignored(tmp_path):
    ws = tmp_path / "workspace"
    make(ws, "a", HEADER, "- [x] Блок 1")
    assert scan_topics(ws)[0].status == "done"


def test_bad_deadline_ignored(tmp_path):
    ws = tmp_path / "workspace"
    make(ws, "a", HEADER.replace("2026-11-30", "30.11."), "- [ ] Блок 1")
    assert scan_topics(ws)[0].deadline is None


def test_sorted_by_folder_name(tmp_path):
    ws = tmp_path / "workspace"
    make(ws, "b", HEADER, "- [ ] x")
    make(ws, "a", HEADER, "- [ ] x")
    assert [t.path for t in scan_topics(ws)] == ["workspace/a", "workspace/b"]


@pytest.mark.parametrize("heading", ["## Postup", "## Progress", "## Pokrok"])
def test_progress_heading_in_lesson_language(tmp_path, heading):
    # Older plans were written with headings translated into the lesson language.
    ws = tmp_path / "workspace"
    d = ws / "mihule"
    d.mkdir(parents=True)
    (d / "plan.md").write_text(
        f"# Mihule\n\n- Datum vytvoření: 2026-09-28\n\n{heading}\n\n- [x] Blok 1\n- [x] Test\n\n"
        "## Deník\n\n## Blok 1\n\n- [ ] not progress\n",
        encoding="utf-8",
    )
    assert scan_topics(ws)[0].status == "done"
