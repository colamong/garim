from datetime import date

import pytest

from garim import Kind, Policy, mask, scan

REFORM = date(2095, 10, 5)
POLICY = Policy(rrn_reform_date=REFORM)
SHOW_ALL = Policy(rrn_reform_date=REFORM, thresholds={Kind.RRN: 0})


def score(text):
    findings = scan(text, SHOW_ALL)
    assert len(findings) <= 1
    return findings[0].score if findings else None


@pytest.mark.parametrize(
    ("text", "expected_score", "expected_text"),
    [
        ("900101-3000001", 80, "[주민번호]"),
        ("900101-3000002", 50, "[주민번호]"),
        ("960101-3000006", 60, "[주민번호]"),
        ("9001013000001", 60, "[주민번호]"),
        ("9001013000002", 30, "9001013000002"),
        ("9601013000006", 40, "9601013000006"),
        ("주민번호 9001013000002", 60, "주민번호 [주민번호]"),
        ("주민번호 9601013000006", 70, "주민번호 [주민번호]"),
        ("900101 3000001", 80, "[주민번호]"),
        ("９００１０１－３０００００１", 80, "[주민번호]"),
        ("900101\u00a03000001", 80, "[주민번호]"),
        ("900101 - 3000001", 60, "[주민번호]"),
        ("900101- 3000002", 30, "900101- 3000002"),
        ("주민번호 900101 -3000002", 60, "주민번호 [주민번호]"),
        ("주민번호 900101  3000002", 60, "주민번호 [주민번호]"),
        ("900101  3000001", 60, "[주민번호]"),
        ("900101  3000002", 30, "900101  3000002"),
        ("260102 - 3500000", 30, "260102 - 3500000"),
    ],
)
def test_score_and_masking(text, expected_score, expected_text):
    assert score(text) == expected_score
    assert mask(text, POLICY).text == expected_text


def test_lower_threshold_masks_number_without_separator():
    policy = Policy(rrn_reform_date=REFORM, thresholds={Kind.RRN: 40})

    assert mask("9601013000006", policy).text == "[주민번호]"
    assert mask("9001013000002", policy).text == "9001013000002"


def test_score_is_capped_at_100():
    assert score("주민번호 900101-3000001") == 100


@pytest.mark.parametrize(
    "text",
    [
        "901301-3000001",
        "900001-3000001",
        "900100-3000001",
        "900132-3000001",
        "900431-3000001",
        "900101-9000001",
        "900101-0000001",
        "900229-3000001",
        "1900101-3000001",
        "900101-30000012",
        "900101-3000001-22",
        "900101-3000001.2",
        "12-900101-3000001",
        "1.900101-3000001",
        "A900101-3000001",
        "900101-3000001A",
        "900101--3000001",
        "900101   3000001",
        "900101 . 3000001",
        "900101.3000001",
        "900101-300000",
    ],
)
def test_not_a_registration_number(text):
    assert score(text) is None
    assert mask(text, SHOW_ALL).text == text


def test_leap_day_is_checked_against_the_full_year():
    assert score("900229-3000001") is None
    assert score("960229-3000001") is not None


@pytest.mark.parametrize("text", ["900101-3000001-", "900101-3000001.", "900101-3000001입니다"])
def test_trailing_punctuation_and_hangul_end_the_number(text):
    assert mask(text, POLICY).text == "[주민번호]" + text[14:]


@pytest.mark.parametrize(
    ("resident", "foreigner"),
    [("900101-3000001", "900101-7000004"), ("900101-1000006", "900101-5000009")],
)
def test_foreigner_checksum_adds_two(resident, foreigner):
    """외국인등록번호의 체크 숫자는 주민등록번호 공식의 값에 2를 더한 값이다."""
    policy = Policy(rrn_reform_date=date(2100, 1, 1), thresholds={Kind.RRN: 0})
    for text in (resident, foreigner):
        assert [finding.score for finding in scan(text, policy)] == [80]


@pytest.mark.parametrize(
    "word",
    [
        *["주민등록번호", "주민번호", "외국인등록번호", "외국인번호", "생년월일"],
        *["주민등록 번호", "주민 번호", "외국인등록 번호", "외국인 번호"],
    ],
)
def test_context_words(word):
    assert score(f"{word}: 9001013000002") == 60


def test_context_word_must_fit_in_32_characters_on_the_left():
    number = "9001013000002"
    assert score("주민번호" + " " * 28 + number) == 60
    assert score("주민번호" + " " * 29 + number) == 30


def test_birth_on_reform_date_counts_as_after_reform():
    assert score("951004-3000001") == 50
    assert score("951005-3000001") == 60


def test_default_reform_date_is_october_2020():
    policy = Policy(thresholds={Kind.RRN: 0})
    assert [finding.score for finding in scan("900101-3000002", policy)] == [60]
    assert [finding.score for finding in scan("900101-1000001", policy)] == [50]


def test_disabled_kind_is_not_masked():
    text = "900101-3000001"
    assert mask(text, Policy(kinds=frozenset({Kind.PHONE}))) == (text, ())
