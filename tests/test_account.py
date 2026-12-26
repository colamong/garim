import pytest

from garim import Kind, Policy, StreamMasker, mask, scan

LABEL = "[계좌번호]"


@pytest.mark.parametrize(
    ("text", "expected", "scores"),
    [
        ("계좌 110-000-000001", f"계좌 {LABEL}", [70]),
        ("계좌 110000000001", f"계좌 {LABEL}", [60]),
        ("국민은행 000000-00-000001", f"국민은행 {LABEL}", [70]),
        ("110-000-000001 신한은행", "110-000-000001 신한은행", []),
        (
            "계좌 110-000-000001, 110-000-000002, 110-000-000003",
            f"계좌 {LABEL}, {LABEL}, {LABEL}",
            [70, 70, 70],
        ),
        ("계좌이체 2026-12-26 010-0000-0000", "계좌이체 2026-12-26 [전화번호]", [80]),
        ("계좌 010-0000-0000", "계좌 [전화번호]", [80]),
        ("계좌 4111-1111-1111-1111", "계좌 [카드번호]", [80]),
        ("계좌이체 거래번호 482019375612", "계좌이체 거래번호 482019375612", []),
        ("계좌이체 확인 482019375612", f"계좌이체 확인 {LABEL}", [60]),
        ("계좌 110-000-000001입니다.", f"계좌 {LABEL}입니다.", [70]),
        ("계좌 １１０－０００－０００００１", f"계좌 {LABEL}", [70]),
    ],
)
def test_masking(text, expected, scores):
    assert mask(text).text == expected
    assert [finding.score for finding in scan(text)] == scores


def test_rule_name_and_kind():
    (finding,) = scan("계좌 110-000-000001")

    assert (finding.kind, finding.rule) == (Kind.ACCOUNT, "account")


@pytest.mark.parametrize("separator", ["", "-"])
def test_ten_to_fourteen_digits(separator):
    accepted = {n for n in range(8, 18) if scan(f"통장 1{separator}" + "0" * (n - 1), ACCOUNT_ONLY)}

    assert accepted == {10, 11, 12, 13, 14}


ACCOUNT_ONLY = Policy(kinds=frozenset({Kind.ACCOUNT}))


@pytest.mark.parametrize(
    "number",
    [
        "110 000 000001",
        "110.000.000001",
        "110--000-000001",
        "A110-000-000001",
        "110-000-000001A",
        "110-000-0000010000",
        "110-000-000001.5",
        "2026-12-26",
    ],
)
def test_not_an_account_number(number):
    text = f"계좌 {number}"

    assert mask(text, ACCOUNT_ONLY).text == text


@pytest.mark.parametrize(
    "word",
    [
        *["계좌", "통장", "입금", "송금", "이체", "국민은행", "신한", "우리은행", "하나은행"],
        *["농협", "기업은행", "카카오뱅크", "토스뱅크", "케이뱅크", "새마을", "신협", "우체국"],
        *["수협", "부산은행", "대구은행", "광주은행", "전북은행", "경남은행", "제주은행"],
        *["SC제일", "씨티"],
    ],
)
def test_context_words(word):
    assert mask(f"{word} 110-000-000001").text == f"{word} {LABEL}"


@pytest.mark.parametrize("word", ["", "우리", "하나", "국민", "기업", "번호", "부산"])
def test_everyday_words_are_not_context(word):
    text = f"{word} 110-000-000001"

    assert mask(text).text == text


def test_context_word_must_fit_in_32_characters_on_the_left():
    assert scan("계좌" + " " * 30 + "110-000-000001")
    assert not scan("계좌" + " " * 31 + "110-000-000001")


def test_previous_account_counts_as_context_within_32_characters():
    first = "계좌 110-000-000001"

    assert len(scan(first + "," + " " * 31 + "110-000-000002")) == 2
    assert len(scan(first + "," + " " * 32 + "110-000-000002")) == 1


def test_previous_item_of_another_kind_is_not_context():
    text = "010-0000-0000, 110-000-000002"

    assert mask(text).text == "[전화번호], 110-000-000002"


@pytest.mark.parametrize("name", ["고객번호", "거래번호", "승인번호", "주문번호", "송장번호"])
def test_other_number_names_right_before_the_number(name):
    number = "110-000-000001"

    assert not scan(f"계좌이체 {name}: {number}")
    assert not scan(f"{name} 계좌 {number}")
    assert len(scan(f"계좌 {number}, {name} {number}")) == 1


@pytest.mark.parametrize("name", ["고객번호", "거래번호", "승인번호", "주문번호", "송장번호"])
def test_account_word_that_names_another_number_is_not_context(name):
    """`이체 거래번호`의 `이체`는 거래번호를 꾸미는 말이다. 번호와 떨어져 있어도 같다."""
    number = "110-000-000001"

    assert not scan(f"이체 {name} 다시 불러 주시겠어요? {number}")
    assert not scan(f"계좌 {number}, 이체 {name} 알려 주세요. {number}")[1:]
    assert scan(f"{name} 말고 계좌를 불러 주시겠어요? {number}")


def test_number_without_context_is_released_immediately():
    masker = StreamMasker(ACCOUNT_ONLY)

    assert masker.feed("금액 110-000").text == "금액 110-000"
    assert masker.feed("-000001").text == "-000001"
