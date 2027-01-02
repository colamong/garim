"""구분자는 항목이 달라도 같은 모양을 받는다. 항목을 더하면 `NUMBERS`에 한 줄을 더한다."""

import pytest

from garim import Kind, mask, scan

NUMBERS = {
    Kind.RRN: ("주민번호 ", ("900101", "3000001")),
    Kind.CARD: ("카드 ", ("4111", "1111", "1111", "1111")),
    Kind.PHONE: ("전화 ", ("010", "0000", "0000")),
    Kind.DRIVER_LICENSE: ("면허 ", ("11", "90", "000000", "10")),
    Kind.ACCOUNT: ("계좌 ", ("110", "000", "000001")),
}
ACCEPTED = ["", "-", " ", "  ", " - ", "- ", " -", "–", " – ", "\u00a0", "\u00a0\u00a0", "－"]
REJECTED = ["--", "   ", " -- ", "-  ", "\n", "\t", " / ", "_"]


@pytest.mark.parametrize("kind", NUMBERS, ids=lambda kind: kind.value)
@pytest.mark.parametrize("separator", ACCEPTED, ids=repr)
def test_every_number_accepts_the_same_separators(kind, separator):
    name, groups = NUMBERS[kind]
    number = separator.join(groups)

    (finding,) = scan(f"{name}{number}입니다")

    assert (finding.kind, finding.start) == (kind, len(name))
    assert finding.end == len(name) + len(number)


@pytest.mark.parametrize("kind", NUMBERS, ids=lambda kind: kind.value)
@pytest.mark.parametrize("separator", REJECTED, ids=repr)
def test_every_number_rejects_the_same_separators(kind, separator):
    name, groups = NUMBERS[kind]
    text = name + separator.join(groups)

    assert mask(text).text == text


@pytest.mark.parametrize(
    "row",
    ["260102  3500000  12", "12  26  150000  10", "2026  123  456789"],
)
def test_columns_of_a_table_are_not_one_number(row):
    assert mask(row).text == row
