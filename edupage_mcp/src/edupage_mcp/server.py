"""MCP server `edupage`: read-only tools over EduPage plus the daily agenda.

Error texts are in Russian: they are read by Claude, which follows the
project's CLAUDE.md (in Russian) and talks to the child in Czech.
"""

from __future__ import annotations

import threading
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Protocol

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from edupage_mcp.agenda import build_agenda
from edupage_mcp.client import EdupageClient, EdupageError, Snapshot
from edupage_mcp.config import (
    AgendaConfig,
    CredentialsError,
    load_config,
    load_credentials,
    project_root,
)
from edupage_mcp.models import _jsonable
from edupage_mcp.topics import scan_topics

CACHE_TTL = timedelta(minutes=10)


class _Client(Protocol):
    def fetch(self) -> Snapshot: ...


def _parse_day(value: str | None, name: str) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ToolError(f"Параметр {name} должен быть датой в формате ГГГГ-ММ-ДД") from None


def _as_dicts(rows: list[Any]) -> list[dict[str, Any]]:
    from dataclasses import asdict

    return [_jsonable(asdict(r)) for r in rows]


class EdupageTools:
    def __init__(
        self,
        root: Path,
        client_factory: Callable[[], _Client] | None = None,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._root = root
        self._factory = client_factory or self._default_client
        self._now = now
        self._client: _Client | None = None
        self._cached: tuple[datetime, Snapshot] | None = None
        # A non-retryable failure (wrong password...) and the credentials file
        # mtime it happened with: no new login until the parent saves the file.
        self._blocked: tuple[str, int | None] | None = None
        # Tools run in worker threads; one EduPage login at a time.
        self._lock = threading.Lock()

    # -- plumbing ---------------------------------------------------------

    def _config(self) -> AgendaConfig:
        try:
            return load_config(self._root / "config" / "agenda.toml")
        except ValueError as e:
            raise ToolError(f"Ошибка в config/agenda.toml: {e}. Покажи это родителю.") from None

    def _default_client(self) -> _Client:
        creds = load_credentials(self._root / "child_info" / "edupage.env")
        return EdupageClient(creds, self._config())

    def _credentials_mtime(self) -> int | None:
        try:
            return (self._root / "child_info" / "edupage.env").stat().st_mtime_ns
        except OSError:
            return None

    @staticmethod
    def _edupage_tool_error(message: str) -> ToolError:
        return ToolError(
            f"EduPage сейчас недоступен или изменился ({message}). Работай по незаконченным "
            "темам из workspace/ и по темам ребёнка; родителю покажи эту ошибку."
        )

    def _snapshot(self) -> Snapshot:
        with self._lock:
            now = self._now()
            if self._cached and now - self._cached[0] < CACHE_TTL:
                return self._cached[1]
            if self._blocked:
                message, mtime = self._blocked
                if mtime == self._credentials_mtime():
                    raise self._edupage_tool_error(message)
                self._blocked = None
            try:
                if self._client is None:
                    self._client = self._factory()
                snap = self._client.fetch()
            except CredentialsError as e:
                raise ToolError(
                    f"Нет доступа к EduPage: {e}. Файл child_info/edupage.env заполняет "
                    "родитель — попроси позвать родителя."
                ) from None
            except OSError as e:
                raise ToolError(
                    f"Не удалось прочитать child_info/edupage.env ({type(e).__name__}). "
                    "Попроси позвать родителя."
                ) from None
            except EdupageError as e:
                # Rebuild the client next time: the parent may have fixed the file.
                self._client = None
                if not e.retryable:
                    self._blocked = (str(e), self._credentials_mtime())
                raise self._edupage_tool_error(str(e)) from None
            self._cached = (now, snap)
            return snap

    def _data(self, cfg: AgendaConfig | None = None) -> Snapshot:
        """The cached snapshot with the current config applied: bad grades by
        today's threshold, ignored subjects removed (unknown names -> warning)."""
        cfg = cfg or self._config()
        snap = self._snapshot()
        ignored = set(cfg.ignored_subjects)
        warnings = list(snap.warnings)
        if unknown := sorted(ignored - set(snap.names)):
            warnings.append(
                f"ignored_subjects in config/agenda.toml: {', '.join(unknown)} not found in "
                f"EduPage (subjects: {', '.join(sorted(snap.names))})"
            )
        grades = [
            replace(g, bad=g.value is not None and g.value > cfg.bad_grade_threshold)
            for g in snap.grades
            if g.subject not in ignored
        ]
        return replace(
            snap,
            grades=grades,
            exams=[e for e in snap.exams if e.subject not in ignored],
            homework=[h for h in snap.homework if h.subject not in ignored],
            names={k: v for k, v in snap.names.items() if k not in ignored},
            warnings=warnings,
        )

    def _today(self, value: str | None = None) -> date:
        return _parse_day(value, "today") or self._now().date()

    # -- tools ------------------------------------------------------------

    def get_agenda(self, today: str | None = None) -> dict[str, Any]:
        day = self._today(today)
        cfg = self._config()
        snap = self._data(cfg)
        # A started topic of an ignored subject drops out, unless the child brought it.
        topics = [
            t for t in scan_topics(self._root / "workspace")
            if t.subject not in cfg.ignored_subjects or "child" in t.sources
        ]
        agenda = build_agenda(snap.grades, snap.exams, snap.homework, topics, snap.names, cfg, day)
        return {**agenda.to_dict(), "warnings": list(snap.warnings)}

    def get_subject_averages(self) -> dict[str, Any]:
        cfg = self._config()
        snap = self._data(cfg)
        agenda = build_agenda(snap.grades, [], [], [], snap.names, cfg, self._today())
        return {"averages": _as_dicts(agenda.averages), "warnings": list(snap.warnings)}

    def get_grades(self, subject: str | None = None, since: str | None = None) -> dict[str, Any]:
        first = _parse_day(since, "since")
        rows = [
            g for g in self._data().grades
            if (subject is None or g.subject == subject) and (first is None or g.date >= first)
        ]
        rows.sort(key=lambda g: g.date, reverse=True)
        return {"grades": _as_dicts(rows)}

    def get_upcoming_exams(self, days: int | None = None) -> dict[str, Any]:
        today = self._today()
        horizon = days if days is not None else self._config().exam_lookahead_days
        last = today + timedelta(days=horizon)
        rows = sorted(
            (e for e in self._data().exams if today <= e.date <= last), key=lambda e: e.date
        )
        return {"exams": _as_dicts(rows)}

    def get_homework(self, subject: str | None = None, since: str | None = None) -> dict[str, Any]:
        first = _parse_day(since, "since")
        rows = [
            h for h in self._data().homework
            if (subject is None or h.subject == subject) and (first is None or h.assigned >= first)
        ]
        rows.sort(key=lambda h: h.assigned, reverse=True)
        return {"homework": _as_dicts(rows)}


_READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=True)


def build_server(tools: EdupageTools) -> MCPServer:
    server = MCPServer(
        "edupage",
        instructions=(
            "Read-only access to the child's EduPage: grades, subject averages, tests, "
            "homework, and get_agenda — the ready daily study agenda. Start a child "
            "session with get_agenda."
        ),
    )

    @server.tool(annotations=_READ_ONLY)
    def get_agenda(today: str | None = None) -> dict[str, Any]:
        """Daily study agenda by the parent's rules: tests in weak subjects, fresh bad
        grades, learning ahead in weak subjects, started topics. `today` (YYYY-MM-DD)
        only for checks; default is the current date."""
        return tools.get_agenda(today)

    @server.tool(annotations=_READ_ONLY)
    def get_subject_averages() -> dict[str, Any]:
        """Weighted average per subject (1 best, 5 worst), grade count, weak or not."""
        return tools.get_subject_averages()

    @server.tool(annotations=_READ_ONLY)
    def get_grades(subject: str | None = None, since: str | None = None) -> dict[str, Any]:
        """Grades of the current half-year, newest first. subject = short name (e.g. 'Čj');
        since = YYYY-MM-DD."""
        return tools.get_grades(subject, since)

    @server.tool(annotations=_READ_ONLY)
    def get_upcoming_exams(days: int | None = None) -> dict[str, Any]:
        """Tests in all subjects from today for `days` days (default from config)."""
        return tools.get_upcoming_exams(days)

    @server.tool(annotations=_READ_ONLY)
    def get_homework(subject: str | None = None, since: str | None = None) -> dict[str, Any]:
        """Homework from the last 60 days; `topic` is null when it only lists exercises.
        Homework is a hint about the current topic only — never solve it for the child."""
        return tools.get_homework(subject, since)

    return server


def main() -> None:
    build_server(EdupageTools(project_root())).run("stdio")
