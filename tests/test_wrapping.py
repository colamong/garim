"""기호에 싸인 값, 숫자 표, 이모지와 풀어쓴 한글."""

import unicodedata

import pytest

from garim import Kind, Policy, mask, scan

PHONE = "010-0000-0000"
RRN = "900101-3000001"


@pytest.mark.parametrize(
    "wrapper",
    [
        "**{}**",
        "`{}`",
        "_{}_",
        "| {} |",
        "- {}",
        "[전화](tel:{})",
        '{{"phone":"{}"}}',
        '{{"phone": "{}", "age": 3}}',
        "https://example.com/?tel={}&x=1",
        "https://example.com/{}/",
        "<b>{}</b>",
        "“{}”",
        "{}.",
        "{}, ",
        "{}\n",
        "{}?",
    ],
)
@pytest.mark.parametrize(("value", "label"), [(PHONE, "[전화번호]"), (RRN, "[주민번호]")])
def test_only_the_value_is_replaced(wrapper, value, label):
    assert mask(wrapper.format(value)).text == wrapper.format(label)


@pytest.mark.parametrize("separator", ["\t", ",", "\n", "\r\n", " ", "|", ";", "/"])
def test_table_cells_are_masked_separately(separator):
    cells = [PHONE, "010-0000-0001", RRN, "01000000002"]

    result = mask(separator.join(cells))

    assert result.text == separator.join(["[전화번호]", "[전화번호]", "[주민번호]", "[전화번호]"])
    assert [f.end - f.start for f in result.findings] == [len(cell) for cell in cells]


@pytest.mark.parametrize("separator", ["\t", ",", "\n", "\r\n"])
def test_digits_in_neighbouring_cells_are_not_joined(separator):
    for cells in (["010", "0000", "0000"], ["900101", "3000001"]):
        text = separator.join(cells)
        assert mask(text).text == text


@pytest.mark.parametrize(
    "prefix",
    ["😀👩‍👩‍👧", unicodedata.normalize("NFD", "전화는 "), "\ud800", "\u200b", "🇰🇷"],
)
def test_offsets_after_unusual_characters(prefix):
    text = f"{prefix}{PHONE}😀"

    result = mask(text)

    assert result.text == f"{prefix}[전화번호]😀"
    (finding,) = result.findings
    assert text[finding.start : finding.end] == PHONE


def test_decomposed_context_word_is_not_recognised():
    """알고 있는 한계. README에 적는다."""
    policy = Policy(thresholds={Kind.RRN: 0})
    word = "주민번호"
    number = "9001013000002"

    (composed,) = scan(f"{word} {number}", policy)
    (decomposed,) = scan(f"{unicodedata.normalize('NFD', word)} {number}", policy)

    assert composed.score - decomposed.score == 30
