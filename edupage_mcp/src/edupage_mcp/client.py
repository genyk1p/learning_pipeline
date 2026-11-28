"""The only module that talks to EduPage. Read-only.

Uses the unofficial `edupage-api` library (EduPage has no public API).
Only reading calls are made: login, switch_to_child, get_subjects,
get_grades, get_notification_history.

`get_notifications()` is deliberately not used: the library parses it from
data cached at login, so a long-running server would never see new tests.
`get_notification_history()` makes a fresh request every time.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable, Iterable

from edupage_mcp.config import AgendaConfig, Credentials
from edupage_mcp.grades import grade_value, is_bad
from edupage_mcp.homework import exam_from_homework, topic_from_homework
from edupage_mcp.models import Exam, Grade, Homework

EXAM_TYPES = {"exam", "sexam", "oexam", "bexam", "rexam", "pexam", "testing"}
REQUEST_TIMEOUT_S = 20
TIMELINE_LOOKBACK_DAYS = 60


class EdupageError(Exception):
    """EduPage unavailable or changed. The message never contains credentials.

    retryable=False: trying again with the same credentials file will not help
    (wrong password, CAPTCHA, 2FA) and may lock the account behind a CAPTCHA.
    """

    def __init__(self, message: str, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


class _NoRetry(EdupageError):
    """A failure that another login will not fix (and may make worse)."""


# Library exceptions that another login attempt cannot fix, with clear messages.
_FATAL_MESSAGES = {
    "BadCredentialsException": (
        "wrong EduPage username or password in child_info/edupage.env "
        "(or EduPage changed its login page)"
    ),
    "CaptchaException": "EduPage requires a CAPTCHA: log in once in a browser, then retry",
    "SecondFactorFailedException": "EduPage two-factor login failed",
    "InvalidChildException": "EDUPAGE_STUDENT_ID does not belong to this parent account",
    "NotParentException": "the EduPage account is not a parent account",
}


@dataclass(frozen=True)
class Snapshot:
    grades: list[Grade]
    exams: list[Exam]
    homework: list[Homework]
    names: dict[str, str]  # short subject name -> full name
    warnings: list[str] = field(default_factory=list)


def _event_date(value: Any) -> date | None:
    """'2026-11-30' or {'2026-12-21': True, ...} (earliest day)."""
    if isinstance(value, dict):
        days = [d for d in (_event_date(k) for k in value) if d]
        return min(days) if days else None
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _event_type(event: Any) -> str:
    t = getattr(event, "event_type", None)
    return str(getattr(t, "value", t))


def normalize_grade(g: Any, bad_threshold: float) -> Grade:
    raw = g.grade_n
    # Verbal grades and point scores ("4 of 10") are not Czech 1-5 grades.
    countable = not getattr(g, "verbal", False) and getattr(g, "max_points", None) is None
    weight = g.importance if isinstance(g.importance, (int, float)) else 1.0
    return Grade(
        id=str(g.event_id),
        subject=g.subject_name or str(getattr(g, "subject_id", "?")),
        title=(g.title or "").strip(),
        raw="" if raw is None else str(raw),
        value=grade_value(raw) if countable else None,
        bad=is_bad(raw, bad_threshold) if countable else False,
        weight=float(weight),
        date=g.date.date() if hasattr(g.date, "date") else g.date,
    )


def normalize_events(
    events: Iterable[Any], short_by_id: dict[str, str]
) -> tuple[list[Exam], list[Homework], list[str]]:
    exams: list[Exam] = []
    homework: list[Homework] = []
    warnings: list[str] = []
    for e in events:
        data = getattr(e, "additional_data", None)
        if getattr(e, "is_removed", False) or not isinstance(data, dict):
            continue
        if _event_type(e) == "homework":
            text = str(data.get("nazov") or "")
            hw_id = data.get("id")
            if not hw_id:
                warnings.append(f"homework without id skipped: {text[:60]!r}")
                continue
            subject = short_by_id.get(str(data.get("predmetid")), str(data.get("predmetid")))
            due = _event_date(data.get("date"))
            assigned = e.timestamp.date()
            source = f"edupage:homework:{hw_id}"
            homework.append(Homework(source, subject, text, due, assigned, topic_from_homework(text)))
            if announced := exam_from_homework(text, due, assigned):
                exams.append(Exam(source, subject, announced[0], announced[1]))
        elif data.get("typ") in EXAM_TYPES:
            title = str(data.get("name") or "").strip()
            subject = short_by_id.get(str(data.get("subjectid")), str(data.get("subjectid")))
            when = _event_date(data.get("date"))
            if when is None:
                warnings.append(f"test without a readable date skipped: {subject} {title!r}")
                continue
            exams.append(Exam(f"edupage:exam:{e.event_id}", subject, title, when))
    return exams, homework, warnings


def _default_factory() -> Any:
    from edupage_api import Edupage

    return Edupage(request_timeout=REQUEST_TIMEOUT_S)


class EdupageClient:
    def __init__(
        self,
        creds: Credentials,
        cfg: AgendaConfig,
        factory: Callable[[], Any] = _default_factory,
        today: Callable[[], date] = date.today,
    ) -> None:
        self._creds = creds
        self._cfg = cfg
        self._factory = factory
        self._today = today
        self._ep: Any = None

    def _scrub(self, text: str) -> str:
        # Longest first, so a secret containing another is replaced whole;
        # case-insensitive, because URLs lowercase the subdomain.
        for secret in sorted(set(self._creds.secrets()), key=len, reverse=True):
            if secret:
                text = re.sub(re.escape(secret), "***", text, flags=re.IGNORECASE)
        return text

    def _describe(self, error: Exception) -> str:
        name = type(error).__name__
        if name in _FATAL_MESSAGES:
            return _FATAL_MESSAGES[name]
        if isinstance(error, EdupageError):
            return self._scrub(str(error))
        return self._scrub(f"{name}: {error}")

    def _login(self) -> Any:
        ep = self._factory()
        try:
            two_factor = ep.login(self._creds.username, self._creds.password, self._creds.subdomain)
        except Exception as e:
            if type(e).__name__ in _FATAL_MESSAGES:
                raise _NoRetry(self._describe(e)) from None
            raise
        if two_factor is not None:
            raise _NoRetry("EduPage requires 2FA (two-factor login); this account cannot be used")
        try:
            ep.switch_to_child(self._creds.student_id)
        except Exception as e:
            if type(e).__name__ in _FATAL_MESSAGES:
                raise _NoRetry(self._describe(e)) from None
            raise
        return ep

    def _fetch_once(self) -> Snapshot:
        if self._ep is None:
            self._ep = self._login()
        ep = self._ep
        subjects = ep.get_subjects()
        if not subjects:
            raise EdupageError("EduPage returned no subject list")
        short_by_id = {str(s.subject_id): s.short for s in subjects}
        names = {s.short: s.name for s in subjects}
        grades = [normalize_grade(g, self._cfg.bad_grade_threshold) for g in ep.get_grades()]
        events = list(ep.get_notification_history(self._today() - timedelta(days=TIMELINE_LOOKBACK_DAYS)))
        if not grades and any(_event_type(e) == "znamka" for e in events):
            raise EdupageError(
                "timeline has grade notifications but the grade list is empty; "
                "EduPage format may have changed"
            )
        exams, homework, warnings = normalize_events(events, short_by_id)
        return Snapshot(grades, exams, homework, names, warnings)

    def fetch(self) -> Snapshot:
        """Read everything needed for the agenda. One re-login on a transient failure."""
        errors: list[str] = []
        for _ in range(2):
            try:
                return self._fetch_once()
            except _NoRetry as e:
                self._ep = None
                raise EdupageError(str(e), retryable=False) from None
            except Exception as e:  # library/network errors of any kind
                self._ep = None
                errors.append(self._describe(e))
        unique = list(dict.fromkeys(errors))
        raise EdupageError("; then ".join(unique)) from None
