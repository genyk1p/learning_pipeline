import asyncio
from datetime import date, datetime

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from edupage_mcp.client import EdupageError, Snapshot
from edupage_mcp.config import CredentialsError
from edupage_mcp.models import Exam, Grade, Homework
from edupage_mcp.server import EdupageTools, build_server

TODAY = date(2026, 11, 27)


def snapshot() -> Snapshot:
    grades = [
        Grade(str(i), "Čj", f"t{i}", "3", 3.0, True, 1.0, date(2026, 10, 1)) for i in range(3)
    ] + [Grade("9", "M", "Zlomky", "4", 4.0, True, 1.0, date(2026, 11, 25))]
    exams = [Exam("edupage:exam:1", "Čj", "Rod", date(2026, 11, 30))]
    homework = [Homework("edupage:homework:h", "Čj", "Slovní druhy", date(2026, 11, 29), TODAY, "Slovní druhy")]
    return Snapshot(grades, exams, homework, {"Čj": "Český jazyk", "M": "Matematika"})


class FakeClient:
    def __init__(self, snap=None, error: Exception | None = None):
        self.snap = snap or snapshot()
        self.error = error
        self.calls = 0

    def fetch(self):
        self.calls += 1
        if self.error:
            raise self.error
        return self.snap


@pytest.fixture
def root(tmp_path):
    (tmp_path / "workspace").mkdir()
    (tmp_path / "config").mkdir()
    return tmp_path


def make(root, client=None, now=datetime(2026, 11, 27, 15, 0)):
    client = client or FakeClient()
    clock = {"now": now}
    tools = EdupageTools(root, client_factory=lambda: client, now=lambda: clock["now"])
    return tools, client, clock


def test_get_agenda_returns_dict_with_items_and_averages(root):
    tools, _, _ = make(root)
    d = tools.get_agenda()
    assert d["today"] == "2026-11-27"
    assert [i["kind"] for i in d["items"]] == ["exam", "bad_grade", "ahead_weak_subject"]
    assert [(a["subject"], a["weak"]) for a in d["averages"]] == [("M", False), ("Čj", True)]


def test_today_param_parsed(root):
    tools, _, _ = make(root)
    assert tools.get_agenda("2026-12-20")["today"] == "2026-12-20"


def test_bad_today_param_tool_error(root):
    tools, _, _ = make(root)
    with pytest.raises(ToolError, match="ГГГГ-ММ-ДД"):
        tools.get_agenda("27.11.2026")


def test_credentials_error_becomes_tool_error(root):
    def boom():
        raise CredentialsError("Missing or empty in edupage.env: EDUPAGE_PASSWORD")

    tools = EdupageTools(root, client_factory=boom)
    with pytest.raises(ToolError) as e:
        tools.get_agenda()
    assert "EDUPAGE_PASSWORD" in str(e.value) and "родител" in str(e.value)


def test_edupage_error_becomes_tool_error(root):
    tools, _, _ = make(root, FakeClient(error=EdupageError("ConnectionError: timeout")))
    with pytest.raises(ToolError, match="EduPage"):
        tools.get_subject_averages()


def test_missing_credentials_file_real_path(root):
    tools = EdupageTools(root)  # default factory reads root/child_info/edupage.env
    with pytest.raises(ToolError, match="edupage.env"):
        tools.get_agenda()


def test_snapshot_cached_for_ten_minutes(root):
    tools, client, clock = make(root)
    tools.get_agenda()
    tools.get_grades()
    clock["now"] = datetime(2026, 11, 27, 15, 9)
    tools.get_homework()
    assert client.calls == 1
    clock["now"] = datetime(2026, 11, 27, 15, 11)
    tools.get_homework()
    assert client.calls == 2


def test_grades_filtered(root):
    tools, _, _ = make(root)
    d = tools.get_grades(subject="M", since="2026-11-01")
    assert [g["title"] for g in d["grades"]] == ["Zlomky"]
    assert d["grades"][0]["date"] == "2026-11-25"


def test_upcoming_exams_all_subjects(root):
    tools, _, _ = make(root)
    assert [e["title"] for e in tools.get_upcoming_exams()["exams"]] == ["Rod"]
    assert tools.get_upcoming_exams(days=1)["exams"] == []


def test_homework_filtered(root):
    tools, _, _ = make(root)
    assert len(tools.get_homework(subject="Čj")["homework"]) == 1
    assert tools.get_homework(subject="M")["homework"] == []


def test_server_registers_five_read_only_tools(root):
    tools, _, _ = make(root)
    server = build_server(tools)
    listed = asyncio.run(server.list_tools())
    assert sorted(t.name for t in listed) == [
        "get_agenda", "get_grades", "get_homework", "get_subject_averages", "get_upcoming_exams",
    ]
    assert all(t.annotations and t.annotations.read_only_hint for t in listed)


def test_agenda_carries_client_warnings(root):
    snap = snapshot()
    snap.warnings.append("test without a readable date skipped: Čj 'Rod'")
    tools, _, _ = make(root, FakeClient(snap))
    assert tools.get_agenda()["warnings"] == ["test without a readable date skipped: Čj 'Rod'"]


def test_agenda_without_warnings_has_empty_list(root):
    tools, _, _ = make(root)
    assert tools.get_agenda()["warnings"] == []


def test_client_recreated_after_edupage_error(root):
    clients = [FakeClient(error=EdupageError("wrong EduPage username or password")), FakeClient()]
    made = []

    def factory():
        made.append(1)
        return clients[len(made) - 1]

    tools = EdupageTools(root, client_factory=factory)
    with pytest.raises(ToolError):
        tools.get_agenda()
    assert tools.get_agenda()["today"]  # parent fixed the file: a new client is built
    assert len(made) == 2


def test_parallel_calls_fetch_once(root):
    import threading
    import time

    class SlowClient(FakeClient):
        def fetch(self):
            time.sleep(0.05)
            return super().fetch()

    client = SlowClient()
    tools = EdupageTools(root, client_factory=lambda: client)
    threads = [threading.Thread(target=tools.get_homework) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert client.calls == 1


def test_unreadable_credentials_file_becomes_tool_error(root):
    def boom():
        raise PermissionError("denied")

    tools = EdupageTools(root, client_factory=boom)
    with pytest.raises(ToolError, match="edupage.env"):
        tools.get_agenda()


def test_wrong_password_not_retried_until_file_changes(root):
    env = root / "child_info" / "edupage.env"
    env.parent.mkdir()
    env.write_text("x", encoding="utf-8")
    bad = FakeClient(error=EdupageError("wrong EduPage username or password", retryable=False))
    good = FakeClient()
    clients = [bad, good]
    tools = EdupageTools(root, client_factory=lambda: clients.pop(0))
    with pytest.raises(ToolError):
        tools.get_agenda()
    with pytest.raises(ToolError, match="username or password"):
        tools.get_agenda()
    assert bad.calls == 1  # no second login with the same wrong password
    import os
    st = env.stat()
    os.utime(env, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))  # parent saved the file
    assert tools.get_agenda()["today"]
    assert good.calls == 1


def test_transient_error_is_retried_on_next_call(root):
    clients = [FakeClient(error=EdupageError("ConnectionError: timeout")), FakeClient()]
    tools = EdupageTools(root, client_factory=lambda: clients.pop(0))
    with pytest.raises(ToolError):
        tools.get_agenda()
    assert tools.get_agenda()["today"]


def ignore(root, *subjects):
    quoted = ", ".join(f'"{s}"' for s in subjects)
    (root / "config" / "agenda.toml").write_text(f"ignored_subjects = [{quoted}]\n", encoding="utf-8")


def test_ignored_subject_left_out_of_agenda_and_averages(root):
    ignore(root, "M")
    tools, _, _ = make(root)
    d = tools.get_agenda()
    assert all(i["subject"] != "M" for i in d["items"])
    assert [a["subject"] for a in d["averages"]] == ["Čj"]
    assert [a["subject"] for a in tools.get_subject_averages()["averages"]] == ["Čj"]


def test_ignored_subject_left_out_of_grades_exams_homework(root):
    ignore(root, "Čj")
    tools, _, _ = make(root)
    assert [g["subject"] for g in tools.get_grades()["grades"]] == ["M"]
    assert tools.get_grades(subject="Čj")["grades"] == []
    assert tools.get_upcoming_exams()["exams"] == []
    assert tools.get_homework()["homework"] == []


def test_ignored_subjects_change_without_restart(root):
    tools, client, _ = make(root)
    assert any(g["subject"] == "M" for g in tools.get_grades()["grades"])
    ignore(root, "M")
    assert all(g["subject"] != "M" for g in tools.get_grades()["grades"])
    assert client.calls == 1  # cached snapshot, filtered on read


def test_bad_grade_threshold_change_without_restart(root):
    tools, _, _ = make(root)
    assert all(g["bad"] for g in tools.get_grades()["grades"])  # 3 and 4 > 2.2
    (root / "config" / "agenda.toml").write_text("bad_grade_threshold = 3.5\n", encoding="utf-8")
    assert {g["raw"]: g["bad"] for g in tools.get_grades()["grades"]} == {"3": False, "4": True}


def test_started_topic_of_ignored_subject_left_out(root):
    for name, src in (("a_m", "edupage:grade:9"), ("b_mine", "child")):
        d = root / "workspace" / name
        d.mkdir()
        (d / "plan.md").write_text(
            f"# T\n\n- Источник: {src}\n- Предмет: M\n\n## Прогресс\n\n- [ ] Блок 1\n", encoding="utf-8"
        )
    ignore(root, "M")
    tools, _, _ = make(root)
    folders = [i["folder"] for i in tools.get_agenda()["items"] if i["folder"]]
    assert folders == ["workspace/b_mine"]  # the child's own topic stays


def test_unknown_ignored_subject_warns(root):
    ignore(root, "M", "TV")
    tools, _, _ = make(root)
    for result in (tools.get_agenda(), tools.get_subject_averages()):
        assert any("TV" in w and "ignored_subjects" in w for w in result["warnings"])
        assert not any('"M"' in w for w in result["warnings"])
