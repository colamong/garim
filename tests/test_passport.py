import pytest

from garim import Kind, Policy, StreamMasker, mask, scan

LABEL = "[여권번호]"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("여권번호 M00000001입니다", f"여권번호 {LABEL}입니다"),
        ("여권: M000A0001", f"여권: {LABEL}"),
        ("여권 번호 PM0000001", f"여권 번호 {LABEL}"),
        ("Passport no. TK0000001", f"Passport no. {LABEL}"),
        ("M00000001 (여권번호)", f"{LABEL} (여권번호)"),
        ("M00000001 PASSPORT", f"{LABEL} PASSPORT"),
        ("M00000001 (PassPort no.)", f"{LABEL} (PassPort no.)"),
        ("M00000001은 여권번호", f"{LABEL}은 여권번호"),
    ],
)
def test_masked_next_to_the_word(text, expected):
    assert mask(text).text == expected
    (finding,) = scan(text)
    assert (finding.kind, finding.score, finding.rule) == (Kind.PASSPORT, 80, "passport")


@pytest.mark.parametrize(
    "text",
    [
        "M00000001",
        "모델명 M00000001 재고",
        "여권 M0000001",
        "여권 M000000012",
        "여권 AM00000001",
        "여권 m00000001",
        "여권 xM00000001",
        "여권 M00000001-2",
        "여권 PMX000001",
    ],
)
def test_not_masked(text):
    assert mask(text).text == text


@pytest.mark.parametrize("letter", "MSRGD")
def test_current_korean_format_needs_no_word(letter):
    (finding,) = scan(f"제출하신 {letter}000A0001 확인했습니다")

    assert (finding.kind, finding.score) == (Kind.PASSPORT, 60)
    assert not scan("제출하신 K000A0001 확인했습니다")


def test_lower_threshold_masks_without_the_word():
    policy = Policy(thresholds={Kind.PASSPORT: 40})

    assert mask("모델명 M00000001 재고", policy).text == f"모델명 {LABEL} 재고"


def test_word_must_fit_in_32_characters_on_the_left():
    assert scan("여권" + " " * 30 + "M00000001")
    assert not scan("여권" + " " * 31 + "M00000001")


def test_ordinary_words_are_released_immediately():
    masker = StreamMasker(Policy(kinds=frozenset({Kind.PASSPORT})))

    assert masker.feed("Model").text == "Model"
