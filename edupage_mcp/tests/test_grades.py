from datetime import date

import pytest

from edupage_mcp.config import AgendaConfig
from edupage_mcp.grades import grade_value, is_bad, subject_averages
from edupage_mcp.models import Grade


@pytest.mark.parametrize(
    "raw, expected",
    [
        (1.0, 1.0),
        (3, 3.0),
        ("2", 2.0),
        ("1+", 1.0),
        ("1-", 1.5),
        ("+2", 1.5),
        ("2-", 2.5),
        ("3+", 2.5),
        ("4-", 4.5),
        ("1/2", 1.5),
        ("2/3", 2.5),
        ("5-", 5.0),
        ("umí", None),
        ("nakreslit obrázek", None),
        ("1(present simple sentences)", None),
        (None, None),
        (7.0, None),
    ],
)
def test_grade_value(raw, expected):
    assert grade_value(raw) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("3+", True),
        ("3-", True),
        ("4-", True),
        ("2-", True),
        ("2/3", True),
        (3.0, True),
        (5, True),
        ("+2", False),
        ("1-", False),
        ("1/2", False),
        ("1/3", False),
        (2.0, False),
        ("umí", False),
        (None, False),
    ],
)
def test_is_bad(raw, expected):
    assert is_bad(raw, 2.2) is expected


def test_is_bad_uses_threshold():
    assert is_bad("2", 1.9) is True
    assert is_bad("2-", 2.5) is False


def g(subject: str, value: float | None, weight: float = 1.0) -> Grade:
    return Grade(
        id="x", subject=subject, title="t", raw=str(value), value=value,
        bad=False, weight=weight, date=date(2026, 11, 1),
    )


CFG = AgendaConfig()


def test_weighted_average():
    [avg] = subject_averages([g("M", 1, 1), g("M", 3, 0.5), g("M", 2, 2)], {}, CFG)
    assert avg.average == pytest.approx((1 + 1.5 + 4) / 3.5)
    assert avg.count == 3
    assert avg.weak is False


def test_weak_needs_min_grades():
    [two] = subject_averages([g("D", 4), g("D", 4)], {}, CFG)
    assert two.average == 4.0 and two.weak is False
    [three] = subject_averages([g("D", 3), g("D", 3), g("D", 3)], {}, CFG)
    assert three.weak is True


def test_exactly_threshold_not_weak():
    [avg] = subject_averages([g("M", 2), g("M", 2), g("M", 2)], {}, CFG)
    assert avg.weak is False


def test_default_weak_threshold_is_2_2():
    # 2.17 is not weak, 2.33 is.
    [ok] = subject_averages([g("M", 2), g("M", 2), g("M", 2.5)], {}, CFG)
    assert ok.weak is False
    [weak] = subject_averages([g("M", 2), g("M", 2.5), g("M", 2.5)], {}, CFG)
    assert weak.weak is True


def test_skips_none_value_and_zero_weight():
    [avg] = subject_averages([g("M", 1), g("M", None), g("M", 5, 0)], {}, CFG)
    assert avg.average == 1.0
    assert avg.count == 1


def test_subject_with_only_unnumbered_grades():
    [avg] = subject_averages([g("Vv", None)], {}, CFG)
    assert avg.average is None and avg.count == 0 and avg.weak is False


def test_full_name_and_sorting():
    res = subject_averages(
        [g("M", 1), g("Čj", 3), g("Vv", None)], {"Čj": "Český jazyk"}, CFG
    )
    assert [a.subject for a in res] == ["Čj", "M", "Vv"]
    assert res[0].name == "Český jazyk"
    assert res[1].name == "M"
