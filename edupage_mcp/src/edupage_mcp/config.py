"""Agenda thresholds and EduPage credentials.

Credential values must never appear in exceptions, reprs or tool output.
"""

from __future__ import annotations

import os
import tomllib
import unicodedata
from dataclasses import dataclass, field, fields
from pathlib import Path


@dataclass(frozen=True)
class AgendaConfig:
    weak_average_threshold: float = 2.2  # average > threshold => weak subject
    bad_grade_threshold: float = 2.2  # grade value > threshold => bad grade
    bad_grade_window_days: int = 14
    exam_lookahead_days: int = 7
    ahead_lookahead_days: int = 7
    min_grades_for_weak: int = 3
    # Short subject names left out entirely (grades, tests, homework).
    ignored_subjects: tuple[str, ...] = ()


def load_config(path: Path) -> AgendaConfig:
    """Read thresholds from TOML; a missing file means defaults."""
    if not path.exists():
        return AgendaConfig()
    data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    types = {f.name: f.type for f in fields(AgendaConfig)}
    unknown = sorted(set(data) - set(types))
    if unknown:
        raise ValueError(f"Unknown keys in {path.name}: {', '.join(unknown)}")
    for key, value in data.items():
        if key == "ignored_subjects":
            if not isinstance(value, list) or not all(isinstance(s, str) for s in value):
                raise ValueError(f"{key} in {path.name} must be a list of subject short names")
            data[key] = tuple(unicodedata.normalize("NFC", s.strip()) for s in value)
            continue
        allowed = (int, float) if types[key] == "float" else (int,)
        if isinstance(value, bool) or not isinstance(value, allowed):
            kind = "a number" if types[key] == "float" else "a whole number"
            raise ValueError(f"{key} in {path.name} must be {kind}")
        if key.endswith("_threshold") and not 1 <= value < 5:
            raise ValueError(f"{key} in {path.name} must be between 1 and 5 (Czech grade scale)")
    return AgendaConfig(**data)


class CredentialsError(Exception):
    """Credentials missing or malformed. The message never contains values."""


@dataclass(frozen=True)
class Credentials:
    username: str = field(repr=False)
    password: str = field(repr=False)
    subdomain: str = field(repr=False)
    student_id: int = field(repr=False)

    def secrets(self) -> tuple[str, ...]:
        return (self.username, self.password, self.subdomain, str(self.student_id))


REQUIRED_KEYS = (
    "EDUPAGE_USERNAME",
    "EDUPAGE_PASSWORD",
    "EDUPAGE_SUBDOMAIN",
    "EDUPAGE_STUDENT_ID",
)


def load_credentials(path: Path) -> Credentials:
    if not path.exists():
        raise CredentialsError(f"File {path.name} not found ({path.parent.name}/{path.name})")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        # The exception would carry the raw file bytes, i.e. the password.
        raise CredentialsError(f"{path.name} must be saved as UTF-8") from None
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    missing = [k for k in REQUIRED_KEYS if not values.get(k)]
    if missing:
        raise CredentialsError(f"Missing or empty in {path.name}: {', '.join(missing)}")
    raw_id = values["EDUPAGE_STUDENT_ID"]
    digits = raw_id.removeprefix("-")  # EduPage ids are often negative
    if not (digits.isascii() and digits.isdigit()):
        raise CredentialsError("EDUPAGE_STUDENT_ID must be a number")
    student_id = int(raw_id)
    return Credentials(
        username=values["EDUPAGE_USERNAME"],
        password=values["EDUPAGE_PASSWORD"],
        subdomain=values["EDUPAGE_SUBDOMAIN"],
        student_id=student_id,
    )


def project_root() -> Path:
    env = os.environ.get("LEARNING_PIPELINE_ROOT")
    if env:
        return Path(env)
    # edupage_mcp/src/edupage_mcp/config.py -> project root
    return Path(__file__).resolve().parents[3]
