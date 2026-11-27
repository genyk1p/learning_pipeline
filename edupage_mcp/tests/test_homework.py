from datetime import date

import pytest

from edupage_mcp.homework import clean_text, exam_from_homework, topic_from_homework


def test_clean_text_strips_changed_prefix():
    assert clean_text("Změněné: PS str. 24 ") == "PS str. 24"
    assert clean_text("  Naučte se ") == "Naučte se"


@pytest.mark.parametrize(
    "text",
    [
        "PS II - 95/A6",
        "Dokončení cvičení uč. 43/1",
        "PS I - str. 72 - na čtvrtek ",
        "Str. 99 - PS II",
        "pracovní sešit",
        "Změněné: Uč. 51/6,6, 50/4, 48/9 - na 27. 11.",
        "PS II - dokončit příklady 87/A5, A7, 88/A11",
        "PS II s. 12/3, s. 13/5",
        "Pracovní list č. 5",
        "WB p. 45, ex. 3",
        "Učebnice str. 20 - přečíst a odpovědět na otázky",
        "",
    ],
)
def test_exercise_reference_has_no_topic(text):
    assert topic_from_homework(text) is None


@pytest.mark.parametrize(
    "text, expected",
    [
        ('Naučte se časovat sloveso "heiBen"', 'Naučte se časovat sloveso "heiBen"'),
        (
            "Změněné: procvičit Wh Q, Yes/No Q, slovíčka 1B",
            "procvičit Wh Q, Yes/No Q, slovíčka 1B",
        ),
        ("Uč. str. 45 - zlomky", "Uč. str. 45 - zlomky"),
        ("Zlomky", "Zlomky"),
    ],
)
def test_topic_found(text, expected):
    assert topic_from_homework(text) == expected


def test_exam_with_date_in_text():
    res = exam_from_homework(
        "Příprava na test - slovní úlohy - pondělí 30.11.",
        due=date(2026, 11, 30),
        assigned=date(2026, 11, 27),
    )
    assert res is not None
    title, when = res
    assert when == date(2026, 11, 30)
    assert "slovní úlohy" in title


def test_exam_date_from_due_when_text_has_none():
    res = exam_from_homework("U1 test", due=date(2026, 11, 23), assigned=date(2026, 11, 19))
    assert res == ("U1 test", date(2026, 11, 23))


def test_pisemka_detected():
    res = exam_from_homework(
        "Písemka přírodní podmínky Ameriky str. 31, dobře nastudujte.",
        due=date(2026, 11, 4),
        assigned=date(2026, 11, 2),
    )
    assert res is not None and res[1] == date(2026, 11, 4)


def test_changed_prefix_removed_from_exam_title():
    res = exam_from_homework(
        "Změněné: PS str. 24 (Slovesa - test)", due=date(2026, 11, 25), assigned=date(2026, 11, 20)
    )
    assert res is not None and not res[0].startswith("Změněné")


def test_not_an_exam():
    assert exam_from_homework("PS II - 95/A6", due=date(2026, 11, 19), assigned=date(2026, 11, 12)) is None


def test_word_containing_test_is_not_exam():
    assert exam_from_homework("Protestanti a katolíci", due=date(2026, 11, 19), assigned=date(2026, 11, 12)) is None


def test_date_before_assigned_rolls_to_next_year():
    res = exam_from_homework("test 5.1.", due=None, assigned=date(2026, 12, 20))
    assert res is not None and res[1] == date(2027, 1, 5)


def test_exam_without_any_date_is_ignored():
    assert exam_from_homework("test", due=None, assigned=date(2026, 11, 1)) is None


def test_invalid_date_in_text_falls_back_to_due():
    res = exam_from_homework("test 31.2.", due=date(2026, 3, 2), assigned=date(2026, 2, 20))
    assert res is not None and res[1] == date(2026, 3, 2)


def test_page_and_exercise_numbers_are_not_a_date():
    # "str. 12. 4. cvičení" is page 12, exercise 4 — not 12 April
    res = exam_from_homework("Test – PS str. 12. 4. cvičení", due=date(2026, 11, 28), assigned=date(2026, 11, 27))
    assert res is not None and res[1] == date(2026, 11, 28)


def test_far_text_date_falls_back_to_due():
    res = exam_from_homework("test 12.4.", due=date(2026, 11, 28), assigned=date(2026, 11, 27))
    assert res is not None and res[1] == date(2026, 11, 28)
