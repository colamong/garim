import re

import pytest

from garim import Kind, Policy, StreamMasker, mask, scan
from tests.splits import two_splits

LABEL = "[카드번호]"
CARD_ONLY = Policy(kinds=frozenset({Kind.CARD}), thresholds={Kind.CARD: 0})


def with_check_digit(payload: str) -> str:
    """Luhn 체크 숫자를 붙인다."""
    total = sum(
        sum(map(int, str(int(digit) * (2 if index % 2 == 0 else 1))))
        for index, digit in enumerate(reversed(payload))
    )
    return payload + str(-total % 10)


def card(prefix: str, length: int) -> str:
    return with_check_digit(prefix.ljust(length - 1, "0"))


def test_helper_matches_known_test_numbers():
    assert with_check_digit("411111111111111") == "4111111111111111"
    assert with_check_digit("37828224631000") == "378282246310005"


@pytest.mark.parametrize(
    ("text", "score"),
    [
        ("4111-1111-1111-1111", 80),
        ("4111 1111 1111 1111", 80),
        ("4111111111111111", 60),
        ("3782 822463 10005", 80),
        ("４１１１－１１１１－１１１１－１１１１", 80),
    ],
)
def test_masked_with_score(text, score):
    assert mask(text).text == LABEL
    (finding,) = scan(text)
    assert (finding.kind, finding.score, finding.rule) == (Kind.CARD, score, "card")


@pytest.mark.parametrize("before", ["카드번호 ", "신용카드: ", '{"card":"', "Card no. "])
def test_context_word_raises_the_score(before):
    (finding,) = scan(before + "4111111111111111")

    assert finding.score == 80


ACCEPTED = {
    (14,): ["300", "305", "36", "38"],
    (15,): ["34", "37"],
    (16,): ["51", "55", "2221", "2720", "3528", "3589", "9"],
    (16, 19): ["4"],
    (16, 17, 18, 19): ["62"],
    (): ["1", "2220", "2721", "306", "35", "3527", "3590", "50", "56", "61", "7"],
}


@pytest.mark.parametrize(
    ("prefix", "lengths"),
    [(prefix, lengths) for lengths, prefixes in ACCEPTED.items() for prefix in prefixes],
)
def test_prefixes_and_lengths(prefix, lengths):
    accepted = tuple(n for n in range(12, 22) if scan(card(prefix, n), CARD_ONLY))

    assert accepted == lengths


@pytest.mark.parametrize(
    ("number", "groups"),
    [
        (card("36", 14), (4, 6, 4)),
        (card("37", 15), (4, 6, 5)),
        (card("51", 16), (4, 4, 4, 4)),
        (card("62", 17), (4, 4, 4, 4, 1)),
        (card("4", 19), (4, 4, 4, 4, 3)),
    ],
)
@pytest.mark.parametrize("separator", ["-", " "])
def test_groups(number, groups, separator):
    parts, start = [], 0
    for size in groups:
        parts.append(number[start : start + size])
        start += size
    text = separator.join(parts)

    for chunks in ([text], list(text)):
        masker = StreamMasker(CARD_ONLY)
        outputs = [masker.feed(chunk).text for chunk in chunks] + [masker.finish().text]
        assert "".join(outputs) == LABEL


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("카드번호 4111-1111-1111-1112", f"카드번호 {LABEL}"),
        ("4111 1111 1111 1112 카드로 결제", f"{LABEL} 카드로 결제"),
        ("4111 1111 1111 1112(법인카드)", f"{LABEL}(법인카드)"),
        ("카드 3782-822463-10006", f"카드 {LABEL}"),
    ],
)
def test_named_card_is_masked_even_when_a_digit_is_wrong(text, expected):
    assert mask(text, Policy(kinds=frozenset({Kind.CARD}))).text == expected
    assert [finding.score for finding in scan(text)] == [60]


@pytest.mark.parametrize(
    "text",
    [
        "4111-1111-1111-1112",
        "카드 4111111111111112",  # 카드 옆의 붙여 쓴 16자리는 주문번호일 수 있다
        "카드 결제 승인번호 4111-1111-1111-1112",
        "카드 4111-111111111112",
        "4111-1111-1111-1112 확인",
    ],
)
def test_wrong_check_digit_needs_a_name_and_groups(text):
    assert mask(text, Policy(kinds=frozenset({Kind.CARD}))).text == text


@pytest.mark.parametrize(
    "text",
    [
        "4111111111111112",
        "41-111111-1111-1111",
        "4111--1111-1111-1111",
        "4111.1111.1111.1111",
        "4111-1111-1111-1111-1",
        "1-4111-1111-1111-1111",
        "A4111111111111111",
        "4111111111111111A",
        "3782-8224-6310-005",
    ],
)
def test_not_a_card_number(text):
    assert mask(text, CARD_ONLY).text == text


@pytest.mark.parametrize("gap", ["  ", " - "], ids=repr)
@pytest.mark.parametrize("first", ["1111", "1112"])  # 앞 16자리가 Luhn에 맞는 것과 틀린 것
def test_evenly_spread_longer_card(gap, first):
    sixteen = "411111111111" + first
    groups = [*re.findall("....", sixteen), card(sixteen, 19)[-3:]]

    assert mask(gap.join(groups), CARD_ONLY).text == LABEL


@pytest.mark.parametrize(
    "number",
    [
        "4111 1111 1111 1112 123",  # 둘 다 Luhn이 틀림
        "4111 1111 1111 1111 123",  # 16자리만 맞음
        "4111 1111 1111 1111 " + card("4111111111111111", 19)[-3:],  # 둘 다 맞음
        "4111-1111-1111-1112-123",
        "6200 0000 0000 0000 1",
        "6200 0000 0000 0000 123",
    ],
)
def test_last_group_of_a_longer_card_does_not_remain(number):
    text = f"카드 {number} 끝"

    assert mask(text, CARD_ONLY).text == f"카드 {LABEL} 끝"
    for chunks in [list(text), *two_splits(text)]:
        assert stream(chunks) == f"카드 {LABEL} 끝"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("4111111111111111 300원", f"{LABEL} 300원"),
        ("4111 1111 1111 1111 30원", f"{LABEL} 30원"),
        ("4111 1111 1111 1111 1234", f"{LABEL} 1234"),
        ("5555 5555 5555 4444 123", f"{LABEL} 123"),  # 19자리를 쓰지 않는 카드
        ("4111-1111-1111-1111 - 123원", f"{LABEL} - 123원"),
        ("4111 1111 1111 1111  123원", f"{LABEL}  123원"),
        ("카드 4111-1111-1111-1112 - 123원", f"카드 {LABEL} - 123원"),
        ("카드 4111-1111-1111-1112 - 001원", f"카드 {LABEL} - 001원"),  # 19자리는 Luhn이 맞음
    ],
)
def test_number_after_a_card_is_not_its_last_group(text, expected):
    assert mask(text, CARD_ONLY).text == expected


WRONG = "4111-1111-1111-1112"


@pytest.mark.parametrize(
    "before",
    [
        *("card: ", "Card no. ", "card_number=", "cardNumber: ", "creditCard ", "debit card "),
        *("결제카드 ", "카드 번호 ", "카드로 결제 ", "카드뉴스 카드 "),
    ],
)
def test_card_names(before):
    assert mask(before + WRONG).text == before + LABEL


@pytest.mark.parametrize(
    "before",
    [
        *("postcard 주문 ", "scorecard ", "discard ", "cardinal ", "wildcard: "),
        *("카드뉴스 ", "카드 뉴스 ", "카드게임 ", "카드지갑 ", "카드 섹션 "),
        *("메모리카드 ", "메모리 카드 ", "그래픽 카드 ", "포스트카드 "),
    ],
)
def test_words_that_only_contain_card(before):
    assert mask(before + WRONG).text == before + WRONG
    assert [finding.score for finding in scan(before + "4111111111111111")] == [60]


@pytest.mark.parametrize(
    "after", [" 카드뉴스", " 카드 뉴스", " 카드게임", "는 카드 지갑", " 카드리더"]
)
def test_words_after_the_number_that_only_contain_card(after):
    text = WRONG + after

    assert mask(text).text == text
    for chunks in [list(text), *two_splits(text)]:
        assert stream(chunks) == text


@pytest.mark.parametrize("after", [" 카드", " 카드 누", " 카드 게시", " 카드로 결제"])
def test_card_name_after_the_number(after):
    text = WRONG + after

    assert mask(text).text == LABEL + after
    for chunks in [list(text), *two_splits(text)]:
        assert stream(chunks) == LABEL + after


def stream(chunks: list[str]) -> str:
    masker = StreamMasker(CARD_ONLY)
    return "".join([masker.feed(chunk).text for chunk in chunks] + [masker.finish().text])
