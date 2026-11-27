import json
from datetime import date, timedelta

from edupage_mcp.agenda import build_agenda
from edupage_mcp.config import AgendaConfig
from edupage_mcp.models import Exam, Grade, Homework, TopicFolder

TODAY = date(2026, 11, 27)
CFG = AgendaConfig()
NAMES = {"Čj": "Český jazyk", "M": "Matematika", "D": "Dějepis"}


_y, _w, _ = TODAY.isocalendar()
WEEK_CJ = f"edupage:weak:Čj:{_y}-W{_w:02d}"


def days(n: int) -> date:
    return TODAY + timedelta(days=n)


_gid = 0


def grade(subject: str, value: float, when: date = date(2026, 10, 1), bad: bool | None = None) -> Grade:
    global _gid
    _gid += 1
    return Grade(
        id=str(_gid), subject=subject, title=f"{subject} test {_gid}", raw=str(value),
        value=value, bad=value >= 3 if bad is None else bad, weight=1.0, date=when,
    )


WEAK_CJ = [grade("Čj", 3), grade("Čj", 3), grade("Čj", 3)]  # average 3.0, weak
GOOD_M = [grade("M", 1), grade("M", 2), grade("M", 1)]  # average 1.33


def exam(subject: str, when: date, source: str = "edupage:exam:1", title: str = "Písemka") -> Exam:
    return Exam(source=source, subject=subject, title=title, date=when)


def hw(subject: str, topic: str | None, due: date | None, source: str = "edupage:homework:h1",
       assigned: date = TODAY) -> Homework:
    return Homework(source=source, subject=subject, text=topic or "PS 95/A6", due=due,
                    assigned=assigned, topic=topic)


def folder(sources, status="in_progress", subject=None, path="workspace/t", deadline=None):
    return TopicFolder(path=path, sources=tuple(sources), subject=subject, deadline=deadline, status=status)


def agenda(grades=(), exams=(), homework=(), topics=()):
    return build_agenda(list(grades), list(exams), list(homework), list(topics), NAMES, CFG, TODAY)


def kinds(a):
    return [(i.kind, i.subject) for i in a.items]


def test_good_subject_exam_ignored():
    a = agenda(GOOD_M, [exam("M", days(1))])
    assert kinds(a) == []


def test_weak_subject_exam_included_sorted_by_date():
    a = agenda(WEAK_CJ, [exam("Čj", days(5), "edupage:exam:2", "B"), exam("Čj", days(1), "edupage:exam:1", "A")])
    exams = [i for i in a.items if i.kind == "exam"]
    assert [i.topic for i in exams] == ["A", "B"]
    assert exams[0].priority == 1 and exams[0].state == "new" and exams[0].date == days(1)


def test_exam_window_inclusive():
    a = agenda(WEAK_CJ, [
        exam("Čj", days(7), "edupage:exam:7"),
        exam("Čj", days(8), "edupage:exam:8"),
        exam("Čj", days(-1), "edupage:exam:-1"),
        exam("Čj", TODAY, "edupage:exam:0"),
    ])
    assert sorted(s for i in a.items if i.kind == "exam" for s in i.sources) == [
        "edupage:exam:0", "edupage:exam:7"]


def test_bad_grade_window_inclusive():
    a = agenda(GOOD_M + [grade("M", 4, days(-14)), grade("M", 4, days(-15))])
    bad = [i for i in a.items if i.kind == "bad_grade"]
    assert len(bad) == 1 and bad[0].date == days(-14) and bad[0].priority == 2


def test_bad_grade_in_good_subject_included():
    g = grade("M", 4, days(-2))
    a = agenda(GOOD_M + [g])
    [item] = a.items
    assert item.kind == "bad_grade"
    assert item.sources == (f"edupage:grade:{g.id}",)
    assert item.topic == g.title


def test_bad_grades_newest_first():
    a = agenda(GOOD_M + [grade("M", 4, days(-5)), grade("M", 3, days(-1))])
    assert [i.date for i in a.items if i.kind == "bad_grade"] == [days(-1), days(-5)]


def test_exam_event_and_homework_merged():
    a = agenda(WEAK_CJ, [
        exam("Čj", days(3), "edupage:exam:9", "Činný x trpný rod"),
        exam("Čj", days(3), "edupage:homework:h9", "Příprava na test"),
    ])
    [item] = [i for i in a.items if i.kind == "exam"]
    assert item.topic == "Činný x trpný rod"
    assert set(item.sources) == {"edupage:exam:9", "edupage:homework:h9"}


def test_ahead_item_for_weak_subject_with_homework_topics():
    a = agenda(WEAK_CJ + GOOD_M, homework=[
        hw("Čj", "Slovní druhy - opakování", days(2), "edupage:homework:a"),
        hw("Čj", None, days(2), "edupage:homework:b"),
        hw("Čj", "Stará látka", days(-8), "edupage:homework:c"),
        hw("Čj", "Bez termínu", None, "edupage:homework:d", assigned=days(-3)),
        hw("M", "Zlomky", days(2), "edupage:homework:e"),
    ])
    [item] = [i for i in a.items if i.kind == "ahead_weak_subject"]
    assert item.subject == "Čj" and item.priority == 3
    assert [h.topic for h in item.homework_topics] == ["Slovní druhy - opakování", "Bez termínu"]
    assert [h.source for h in item.homework_topics] == ["edupage:homework:a", "edupage:homework:d"]
    assert item.sources == (WEEK_CJ,)
    assert item.topic == "Český jazyk: опережение"


def test_ahead_item_present_without_homework():
    a = agenda(WEAK_CJ)
    assert kinds(a) == [("ahead_weak_subject", "Čj")]


def test_done_and_dropped_folders_remove_items():
    g = grade("M", 4, days(-2))
    a = agenda(GOOD_M + [g], topics=[folder([f"edupage:grade:{g.id}"], "done")])
    assert a.items == []
    a = agenda(WEAK_CJ, topics=[folder([WEEK_CJ], "dropped")])
    assert a.items == []


def test_in_progress_folder_marks_item():
    g = grade("M", 4, days(-2))
    a = agenda(GOOD_M + [g], topics=[folder(["x", f"edupage:grade:{g.id}"], path="workspace/zlomky")])
    [item] = a.items
    assert item.kind == "bad_grade" and item.state == "in_progress" and item.folder == "workspace/zlomky"


def test_orphan_in_progress_grade_older_than_window_kept():
    a = agenda(GOOD_M, topics=[folder(["edupage:grade:old"], subject="M", path="workspace/old")])
    [item] = a.items
    assert item.kind == "in_progress" and item.priority == 2
    assert item.topic == "old" and item.subject == "M" and item.folder == "workspace/old"
    assert item.state == "in_progress"


def test_child_topic_priority_4_and_last():
    a = agenda(WEAK_CJ, topics=[folder(["child"], path="workspace/trojuhelniky")])
    assert [(i.kind, i.priority) for i in a.items] == [("ahead_weak_subject", 3), ("in_progress", 4)]


def test_recovered_subject_keeps_started_topic():
    a = agenda(GOOD_M, [exam("M", days(2), "edupage:exam:5")],
               topics=[folder(["edupage:exam:5"], subject="M", deadline=days(2))])
    [item] = a.items
    assert item.kind == "in_progress" and item.priority == 1 and item.date == days(2)


def test_finished_orphan_folder_not_listed():
    a = agenda(GOOD_M, topics=[folder(["child"], "done")])
    assert a.items == []


def test_priority_order():
    g = grade("M", 4, days(-1))
    a = agenda(WEAK_CJ + GOOD_M + [g], [exam("Čj", days(2))], topics=[folder(["child"])])
    assert [i.priority for i in a.items] == [1, 2, 3, 4]


def test_averages_included():
    a = agenda(WEAK_CJ + GOOD_M)
    assert [(s.subject, s.weak) for s in a.averages] == [("Čj", True), ("M", False)]
    assert a.averages[0].name == "Český jazyk"


def test_to_dict_is_json_serializable():
    a = agenda(WEAK_CJ, [exam("Čj", days(1))], topics=[folder(["child"])])
    d = json.loads(json.dumps(a.to_dict()))
    assert d["items"][0]["date"] == days(1).isoformat()


def test_finished_ahead_folder_from_last_week_does_not_hide_this_week():
    a = agenda(WEAK_CJ, topics=[folder(["edupage:weak:Čj:2026-W47"], "done")])
    assert kinds(a) == [("ahead_weak_subject", "Čj")]


def test_homework_topic_with_done_folder_removed():
    a = agenda(WEAK_CJ, homework=[hw("Čj", "Slovní druhy", days(2), "edupage:homework:a")],
               topics=[folder(["edupage:homework:a"], "done")])
    [item] = a.items
    assert item.homework_topics == ()


def test_homework_topic_with_started_folder_shown_once():
    a = agenda(WEAK_CJ, homework=[hw("Čj", "Slovní druhy", days(2), "edupage:homework:a")],
               topics=[folder(["edupage:homework:a"], subject="Čj", path="workspace/druhy")])
    ahead = [i for i in a.items if i.kind == "ahead_weak_subject"]
    started = [i for i in a.items if i.kind == "in_progress"]
    assert ahead[0].homework_topics == ()
    assert [(i.folder, i.priority) for i in started] == [("workspace/druhy", 3)]


def test_one_folder_for_exam_and_bad_grade_is_one_item():
    g = grade("Čj", 4, days(-1))
    a = agenda(WEAK_CJ + [g], [exam("Čj", days(3), "edupage:exam:5", "Činný x trpný rod")],
               topics=[folder(["edupage:exam:5", f"edupage:grade:{g.id}"], path="workspace/rod")])
    rod = [i for i in a.items if i.folder == "workspace/rod"]
    assert len(rod) == 1
    assert rod[0].priority == 1 and rod[0].topic == "Činný x trpný rod"
    assert set(rod[0].sources) == {"edupage:exam:5", f"edupage:grade:{g.id}"}
