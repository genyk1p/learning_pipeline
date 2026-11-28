from datetime import date, datetime
from types import SimpleNamespace as NS

import pytest

from edupage_mcp.client import (
    EdupageClient,
    EdupageError,
    normalize_events,
    normalize_grade,
)
from edupage_mcp.config import AgendaConfig, Credentials

CREDS = Credentials(username="user-abc", password="pw-xyz", subdomain="school-q", student_id=987654)
SHORT = {"-1": "Čj", "-8": "D", "-12": "M"}


def ev(event_id, event_type, data, ts=datetime(2026, 11, 20, 10, 0)):
    return NS(event_id=event_id, event_type=NS(value=event_type), additional_data=data, timestamp=ts)


def test_subject_id_str_int_negative():
    exams, _, _ = normalize_events(
        [
            ev(1, "event", {"typ": "sexam", "subjectid": "-1", "name": "Rod ", "date": "2026-11-26"}),
            ev(2, "event", {"typ": "sexam", "subjectid": -8, "name": "Vikingové", "date": "2026-11-09"}),
            ev(3, "event", {"typ": "exam", "subjectid": "-99", "name": "X", "date": "2026-11-09"}),
        ],
        SHORT,
    )
    assert [(e.subject, e.title) for e in exams] == [("Čj", "Rod"), ("D", "Vikingové"), ("-99", "X")]
    assert exams[0].source == "edupage:exam:1"
    assert exams[0].date == date(2026, 11, 26)


@pytest.mark.parametrize("typ", ["exam", "sexam", "oexam", "bexam", "rexam", "pexam", "testing"])
def test_exam_types_mapped(typ):
    exams, _, _ = normalize_events(
        [ev(5, "event", {"typ": typ, "subjectid": "-1", "name": "T", "date": "2026-11-26"})], SHORT
    )
    assert len(exams) == 1


@pytest.mark.parametrize("typ", ["culture", "ctlesson", "ttcancel", "schoolevent"])
def test_non_exam_event_ignored(typ):
    exams, hws, _ = normalize_events(
        [ev(5, "event", {"typ": typ, "subjectid": "-1", "name": "T", "date": "2026-11-26"})], SHORT
    )
    assert exams == [] and hws == []


def test_exam_with_dict_date_uses_earliest():
    exams, _, warnings = normalize_events(
        [ev(5, "event", {"typ": "sexam", "subjectid": "-1", "name": "T",
                         "date": {"2026-12-22": True, "2026-12-21": True}})],
        SHORT,
    )
    assert [e.date for e in exams] == [date(2026, 12, 21)] and warnings == []


def test_exam_without_date_gives_warning():
    exams, _, warnings = normalize_events(
        [ev(6, "event", {"typ": "sexam", "subjectid": "-1", "name": "Rod"})], SHORT
    )
    assert exams == []
    assert len(warnings) == 1 and "Rod" in warnings[0]


def test_event_without_payload_ignored():
    exams, hws, warnings = normalize_events([ev(7, "event", None)], SHORT)
    assert exams == [] and hws == [] and warnings == []


def test_removed_event_skipped():
    e = ev(5, "event", {"typ": "sexam", "subjectid": "-1", "name": "T", "date": "2026-11-26"})
    e.is_removed = True
    exams, _, _ = normalize_events([e], SHORT)
    assert exams == []


def test_homework_normalized():
    _, [h], _ = normalize_events(
        [ev(9, "homework", {"id": "A77", "predmetid": "-12", "nazov": "Změněné: Zlomky", "date": "2026-11-30"})],
        SHORT,
    )
    assert h.source == "edupage:homework:A77"
    assert h.subject == "M"
    assert h.due == date(2026, 11, 30)
    assert h.assigned == date(2026, 11, 20)
    assert h.topic == "Zlomky"


def test_homework_exam_announcement_creates_exam():
    exams, hws, _ = normalize_events(
        [ev(9, "homework", {"id": "A7", "predmetid": "-12",
                             "nazov": "Příprava na test - slovní úlohy - pondělí 30.11.", "date": "2026-11-30"})],
        SHORT,
    )
    assert len(hws) == 1
    [e] = exams
    assert e.source == "edupage:homework:A7" and e.subject == "M" and e.date == date(2026, 11, 30)


def test_homework_without_id_gives_warning():
    _, hws, warnings = normalize_events([ev(9, "homework", {"predmetid": "-12", "nazov": "Zlomky"})], SHORT)
    assert hws == [] and len(warnings) == 1


def edu_grade(grade_n, event_id=11, importance=1.0, verbal=False, max_points=None):
    return NS(event_id=event_id, title="Slovesný rod", grade_n=grade_n, date=datetime(2026, 11, 26, 9, 0),
              subject_name="Čj", importance=importance, verbal=verbal, max_points=max_points)


def test_points_grade_not_counted():
    g = normalize_grade(edu_grade(4.0, max_points=10.0), 2.2)
    assert g.value is None and g.bad is False


def test_grade_normalized():
    g = normalize_grade(edu_grade("3+"), 2.2)
    assert (g.id, g.value, g.bad, g.raw, g.date, g.subject) == ("11", 2.5, True, "3+", date(2026, 11, 26), "Čj")


def test_verbal_grade_not_counted():
    g = normalize_grade(edu_grade(1.0, verbal=True), 2.2)
    assert g.value is None and g.bad is False


def test_missing_importance_defaults_to_one():
    assert normalize_grade(edu_grade(2.0, importance=None), 2.2).weight == 1.0


class FakeEdupage:
    def __init__(self, fail_login=None, fail_grades=False, grades=None, subjects=None, events=None):
        self.fail_login = fail_login
        self.fail_grades = fail_grades
        self.grades = [edu_grade(2.0)] if grades is None else grades
        self.subjects = [NS(subject_id=-1, name="Český jazyk", short="Čj")] if subjects is None else subjects
        self.events = events if events is not None else [
            ev(1, "event", {"typ": "sexam", "subjectid": "-1", "name": "Rod", "date": "2026-11-30"})]
        self.child = None
        self.logins = 0
        self.history_from = []

    def login(self, username, password, subdomain):
        self.logins += 1
        if self.fail_login:
            raise self.fail_login
        return None

    def switch_to_child(self, child):
        self.child = child

    def get_subjects(self):
        return self.subjects

    def get_grades(self):
        if self.fail_grades:
            raise RuntimeError("parse error")
        return self.grades

    def get_notifications(self):
        raise AssertionError("cached at login: must not be used")

    def get_notification_history(self, date_from):
        self.history_from.append(date_from)
        return self.events


def factory_from(*fakes):
    queue = list(fakes)
    return lambda: queue.pop(0)


def test_fetch_ok():
    fake = FakeEdupage()
    snap = EdupageClient(CREDS, AgendaConfig(), factory_from(fake)).fetch()
    assert fake.child == 987654
    assert snap.names == {"Čj": "Český jazyk"}
    assert len(snap.grades) == 1 and snap.exams[0].subject == "Čj"


def leak():
    return RuntimeError(f"login failed for {CREDS.username}/{CREDS.password} at {CREDS.subdomain} "
                        f"{CREDS.student_id}")


def test_login_failure_message_has_no_secrets():
    client = EdupageClient(CREDS, AgendaConfig(), factory_from(FakeEdupage(fail_login=leak()),
                                                                FakeEdupage(fail_login=leak())))
    with pytest.raises(EdupageError) as e:
        client.fetch()
    text = str(e.value) + repr(e.value)
    for secret in ("user-abc", "pw-xyz", "school-q", "987654"):
        assert secret not in text
    assert e.value.__cause__ is None and e.value.__suppress_context__


def test_retry_once_then_ok():
    client = EdupageClient(CREDS, AgendaConfig(), factory_from(FakeEdupage(fail_grades=True), FakeEdupage()))
    assert len(client.fetch().grades) == 1


def test_retry_once_then_error():
    client = EdupageClient(CREDS, AgendaConfig(), factory_from(FakeEdupage(fail_grades=True),
                                                                FakeEdupage(fail_grades=True)))
    with pytest.raises(EdupageError, match="parse error"):
        client.fetch()


def test_session_reused_between_fetches():
    fake = FakeEdupage()
    client = EdupageClient(CREDS, AgendaConfig(), factory_from(fake))
    client.fetch()
    client.fetch()  # factory would fail on a second login (empty queue)


def test_two_factor_login_rejected():
    class TwoFactor(FakeEdupage):
        def login(self, *a):
            return object()

    client = EdupageClient(CREDS, AgendaConfig(), factory_from(TwoFactor(), TwoFactor()))
    with pytest.raises(EdupageError, match="2FA"):
        client.fetch()


def test_fetch_reads_fresh_history_each_time():
    fake = FakeEdupage()
    client = EdupageClient(CREDS, AgendaConfig(), factory_from(fake), today=lambda: date(2026, 11, 27))
    client.fetch()
    client.fetch()
    assert fake.history_from == [date(2026, 9, 28), date(2026, 9, 28)]  # 60 days back, every fetch


def test_no_retry_on_bad_credentials():
    from edupage_api.exceptions import BadCredentialsException

    fake = FakeEdupage(fail_login=BadCredentialsException())
    client = EdupageClient(CREDS, AgendaConfig(), factory_from(fake))
    with pytest.raises(EdupageError, match="username or password"):
        client.fetch()
    assert fake.logins == 1


def test_captcha_message_is_actionable():
    from edupage_api.exceptions import CaptchaException

    client = EdupageClient(CREDS, AgendaConfig(), factory_from(FakeEdupage(fail_login=CaptchaException())))
    with pytest.raises(EdupageError, match="CAPTCHA"):
        client.fetch()


def test_no_retry_on_two_factor():
    class TwoFactor(FakeEdupage):
        def login(self, *a):
            self.logins += 1
            return object()

    fake = TwoFactor()
    with pytest.raises(EdupageError):
        EdupageClient(CREDS, AgendaConfig(), factory_from(fake)).fetch()
    assert fake.logins == 1


def test_scrub_case_insensitive_and_longest_first():
    creds = Credentials(username="abc123", password="abc123x", subdomain="School-Q", student_id=-4242)
    err = RuntimeError("host='school-q.edupage.org' user abc123 pass abc123x id -4242")
    client = EdupageClient(creds, AgendaConfig(), factory_from(FakeEdupage(fail_login=err),
                                                                FakeEdupage(fail_login=err)))
    with pytest.raises(EdupageError) as e:
        client.fetch()
    text = str(e.value)
    assert "school-q" not in text.lower() and "abc123" not in text and "4242" not in text
    assert "x " not in text.replace("***", "")


def test_empty_subjects_is_error():
    client = EdupageClient(CREDS, AgendaConfig(), factory_from(FakeEdupage(subjects=[]),
                                                                FakeEdupage(subjects=[])))
    with pytest.raises(EdupageError, match="subject"):
        client.fetch()


def test_empty_grades_with_grade_events_is_error():
    events = [ev(3, "znamka", {"x": 1})]
    client = EdupageClient(CREDS, AgendaConfig(), factory_from(FakeEdupage(grades=[], events=events),
                                                                FakeEdupage(grades=[], events=events)))
    with pytest.raises(EdupageError, match="grade"):
        client.fetch()


def test_empty_grades_without_grade_events_ok():
    snap = EdupageClient(CREDS, AgendaConfig(), factory_from(FakeEdupage(grades=[]))).fetch()
    assert snap.grades == []


def test_both_errors_reported_when_retry_fails_differently():
    first = FakeEdupage(fail_grades=True)
    second = FakeEdupage(fail_login=TimeoutError("timed out"))
    client = EdupageClient(CREDS, AgendaConfig(), factory_from(first, second))
    with pytest.raises(EdupageError) as e:
        client.fetch()
    assert "parse error" in str(e.value) and "timed out" in str(e.value)


def test_warnings_in_snapshot():
    events = [ev(6, "event", {"typ": "sexam", "subjectid": "-1", "name": "Rod"})]
    snap = EdupageClient(CREDS, AgendaConfig(), factory_from(FakeEdupage(events=events))).fetch()
    assert len(snap.warnings) == 1


def test_fatal_errors_marked_not_retryable():
    from edupage_api.exceptions import BadCredentialsException

    client = EdupageClient(CREDS, AgendaConfig(), factory_from(FakeEdupage(fail_login=BadCredentialsException())))
    with pytest.raises(EdupageError) as e:
        client.fetch()
    assert e.value.retryable is False


def test_transient_errors_marked_retryable():
    client = EdupageClient(CREDS, AgendaConfig(), factory_from(FakeEdupage(fail_grades=True),
                                                                FakeEdupage(fail_grades=True)))
    with pytest.raises(EdupageError) as e:
        client.fetch()
    assert e.value.retryable is True
