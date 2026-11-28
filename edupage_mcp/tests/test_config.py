import json
import traceback
from datetime import date
from pathlib import Path

import pytest

from edupage_mcp.config import (
    AgendaConfig,
    CredentialsError,
    load_config,
    load_credentials,
)

CREDS = """# EduPage
EDUPAGE_USERNAME=secret-user
EDUPAGE_PASSWORD=pw123
EDUPAGE_SUBDOMAIN=school-xyz

EDUPAGE_STUDENT_ID=4242
"""
SECRETS = ("secret-user", "pw123", "school-xyz", "4242")


def assert_no_secrets(text: str) -> None:
    for value in SECRETS:
        assert value not in text


def write(tmp_path: Path, name: str, text: str) -> Path:
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_defaults_when_file_missing(tmp_path):
    cfg = load_config(tmp_path / "nope.toml")
    assert cfg == AgendaConfig()
    assert AgendaConfig().weak_average_threshold == 2.2
    assert AgendaConfig().bad_grade_threshold == 2.2
    assert AgendaConfig().bad_grade_window_days == 14
    assert AgendaConfig().exam_lookahead_days == 7
    assert AgendaConfig().ahead_lookahead_days == 7
    assert AgendaConfig().min_grades_for_weak == 3


def test_override_from_toml(tmp_path):
    cfg = load_config(write(tmp_path, "a.toml", "bad_grade_window_days = 10\n"))
    assert cfg.bad_grade_window_days == 10
    assert cfg.weak_average_threshold == 2.2


def test_unknown_key_rejected(tmp_path):
    with pytest.raises(ValueError, match="foo"):
        load_config(write(tmp_path, "a.toml", "foo = 1\n"))


def test_credentials_ok(tmp_path):
    creds = load_credentials(write(tmp_path, "e.env", CREDS))
    assert creds.username == "secret-user"
    assert creds.subdomain == "school-xyz"
    assert creds.student_id == 4242


def test_credentials_missing_file(tmp_path):
    with pytest.raises(CredentialsError, match="edupage.env"):
        load_credentials(tmp_path / "edupage.env")


def test_credentials_missing_key_message_has_no_values(tmp_path):
    text = CREDS.replace("EDUPAGE_PASSWORD=pw123\n", "")
    with pytest.raises(CredentialsError) as e:
        load_credentials(write(tmp_path, "e.env", text))
    assert "EDUPAGE_PASSWORD" in str(e.value)
    assert_no_secrets(str(e.value))


def test_credentials_empty_value_rejected(tmp_path):
    text = CREDS.replace("EDUPAGE_PASSWORD=pw123", "EDUPAGE_PASSWORD=")
    with pytest.raises(CredentialsError, match="EDUPAGE_PASSWORD") as e:
        load_credentials(write(tmp_path, "e.env", text))
    assert_no_secrets(str(e.value))


def test_credentials_student_id_not_number(tmp_path):
    text = CREDS.replace("EDUPAGE_STUDENT_ID=4242", "EDUPAGE_STUDENT_ID=abc")
    with pytest.raises(CredentialsError) as e:
        load_credentials(write(tmp_path, "e.env", text))
    assert "EDUPAGE_STUDENT_ID" in str(e.value)
    tb = "".join(traceback.format_exception(e.value))
    assert "abc" not in tb


def test_credentials_repr_hides_values(tmp_path):
    creds = load_credentials(write(tmp_path, "e.env", CREDS))
    assert_no_secrets(repr(creds))
    assert_no_secrets(str(creds))


def test_credentials_negative_student_id_ok(tmp_path):
    # EduPage person ids are often negative
    text = CREDS.replace("EDUPAGE_STUDENT_ID=4242", "EDUPAGE_STUDENT_ID=-4242")
    assert load_credentials(write(tmp_path, "e.env", text)).student_id == -4242


@pytest.mark.parametrize("bad_id", ["4_242", "--1", "-", "+5", "12a"])
def test_credentials_student_id_digits_only(tmp_path, bad_id):
    text = CREDS.replace("EDUPAGE_STUDENT_ID=4242", f"EDUPAGE_STUDENT_ID={bad_id}")
    with pytest.raises(CredentialsError, match="EDUPAGE_STUDENT_ID"):
        load_credentials(write(tmp_path, "e.env", text))


def test_credentials_utf8_bom_and_crlf(tmp_path):
    p = tmp_path / "e.env"
    p.write_bytes(b"\xef\xbb\xbf" + CREDS.replace("\n", "\r\n").encode("utf-8"))
    creds = load_credentials(p)
    assert creds.username == "secret-user"
    assert creds.student_id == 4242


def test_credentials_non_utf8_file_does_not_leak(tmp_path):
    p = tmp_path / "e.env"
    p.write_bytes(CREDS.replace("pw123", "pw123ě").encode("cp1250"))
    with pytest.raises(CredentialsError, match="UTF-8") as e:
        load_credentials(p)
    assert_no_secrets(repr(e.value) + str(e.value))
    assert_no_secrets("".join(traceback.format_exception(e.value)))


def test_credentials_password_with_equals(tmp_path):
    text = CREDS.replace("EDUPAGE_PASSWORD=pw123", "EDUPAGE_PASSWORD=a=b==")
    assert load_credentials(write(tmp_path, "e.env", text)).password == "a=b=="


def test_commented_key_ignored(tmp_path):
    text = CREDS.replace("EDUPAGE_PASSWORD=pw123", "# EDUPAGE_PASSWORD=old\nEDUPAGE_PASSWORD=new")
    assert load_credentials(write(tmp_path, "e.env", text)).password == "new"
    only_comment = CREDS.replace("EDUPAGE_PASSWORD=pw123", "# EDUPAGE_PASSWORD=old")
    with pytest.raises(CredentialsError, match="EDUPAGE_PASSWORD"):
        load_credentials(write(tmp_path, "f.env", only_comment))


def test_credentials_secrets_lists_all_values(tmp_path):
    creds = load_credentials(write(tmp_path, "e.env", CREDS))
    assert set(creds.secrets()) == set(SECRETS)


def test_config_with_bom(tmp_path):
    p = tmp_path / "a.toml"
    p.write_bytes(b"\xef\xbb\xbf" + b"bad_grade_window_days = 4\n")
    assert load_config(p).bad_grade_window_days == 4


@pytest.mark.parametrize(
    "line", ['weak_average_threshold = "2.5"', "bad_grade_threshold = true", "bad_grade_window_days = 2.5"]
)
def test_config_wrong_type_rejected(tmp_path, line):
    with pytest.raises(ValueError, match="number"):
        load_config(write(tmp_path, "a.toml", line + "\n"))


def test_config_int_allowed_for_float_field(tmp_path):
    assert load_config(write(tmp_path, "a.toml", "weak_average_threshold = 2\n")).weak_average_threshold == 2.0


def test_project_agenda_toml_loads(tmp_path):
    from edupage_mcp.config import project_root

    cfg = load_config(project_root() / "config" / "agenda.toml")
    assert cfg.weak_average_threshold == 2.2
    assert cfg.bad_grade_threshold == 2.2


def test_agenda_to_dict_is_json():
    from edupage_mcp.models import Agenda, AgendaItem, SubjectAverage

    agenda = Agenda(
        today=date(2026, 11, 27),
        items=[AgendaItem(1, "exam", "M", "t", date(2026, 11, 30), ("a",), "new", None)],
        averages=[SubjectAverage("M", "Matematika", 1.5, 3, False)],
    )
    d = json.loads(json.dumps(agenda.to_dict()))
    assert d["today"] == "2026-11-27"
    assert d["items"][0]["date"] == "2026-11-30"
    assert d["items"][0]["sources"] == ["a"]


def test_ignored_subjects_default_empty():
    assert AgendaConfig().ignored_subjects == ()


def test_ignored_subjects_from_toml(tmp_path):
    cfg = load_config(write(tmp_path, "a.toml", 'ignored_subjects = ["Tv", "Vv"]\n'))
    assert cfg.ignored_subjects == ("Tv", "Vv")


@pytest.mark.parametrize("line", ['ignored_subjects = "Tv"', "ignored_subjects = [1]", "ignored_subjects = 3"])
def test_ignored_subjects_wrong_type_rejected(tmp_path, line):
    with pytest.raises(ValueError, match="list of subject short names"):
        load_config(write(tmp_path, "a.toml", line + "\n"))


def test_project_agenda_toml_ignores_practical_subjects():
    from edupage_mcp.config import project_root

    cfg = load_config(project_root() / "config" / "agenda.toml")
    assert set(cfg.ignored_subjects) == {"Vv", "Tv", "Pč", "Hv"}


@pytest.mark.parametrize("line", ["bad_grade_threshold = 22", "weak_average_threshold = 0", "bad_grade_threshold = 5"])
def test_threshold_out_of_scale_rejected(tmp_path, line):
    with pytest.raises(ValueError, match="between 1 and 5"):
        load_config(write(tmp_path, "a.toml", line + "\n"))


def test_ignored_subjects_stripped_and_nfc(tmp_path):
    decomposed = "Pč"  # 'Pč' as P + c + combining caron
    cfg = load_config(write(tmp_path, "a.toml", f'ignored_subjects = [" Tv ", "{decomposed}"]\n'))
    assert cfg.ignored_subjects == ("Tv", "Pč")
