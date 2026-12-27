import random
import sys

import pytest

from garim.chars import FILLER, Normalizer, is_ascii_alnum
from tests.splits import two_splits


def normalize(text):
    return Normalizer().feed(text)


def test_fullwidth_digits_letters_and_hyphen():
    assert normalize("０１０－１２３４") == "010-1234"
    assert normalize("ＡＺａｚ０９") == "AZaz09"


@pytest.mark.parametrize("code", [*range(0x2010, 0x2016), 0x2212, 0xFF0D])
def test_hyphen_variants(code):
    assert normalize(chr(code)) == "-"


@pytest.mark.parametrize("code", [0x00A0, 0x2007, 0x202F, 0x3000])
def test_space_variants(code):
    assert normalize(chr(code)) == " "


def test_other_text_is_unchanged():
    text = "안녕 hello 010-1234\n\t😀 ᄒ\u1161\u11ab ١٢٣ ⑩"

    assert normalize(text) == text


def test_length_never_changes():
    rng = random.Random(1)
    for _ in range(10_000):
        text = "".join(chr(rng.randint(0, sys.maxunicode)) for _ in range(rng.randint(0, 20)))
        assert len(normalize(text)) == len(text)


@pytest.mark.parametrize(
    ("text", "plain"),
    [
        (r"a\nb", f"a{FILLER}\nb"),
        (r"a\\nb", f"a{FILLER}\\nb"),
        (r"\bob", f"{FILLER * 2}ob"),
        (r"\u00410", f"{FILLER * 6}0"),
        (r"\u12가", f"{FILLER * 4}가"),
        (r"\/\"", f'{FILLER}/{FILLER}"'),
        ("\\가", f"{FILLER}가"),
    ],
)
def test_json_escape_is_hidden_whichever_way_it_is_split(text, plain):
    for chunks in [*two_splits(text), list(text)]:
        normalizer = Normalizer()
        assert "".join(map(normalizer.feed, chunks)) == plain


@pytest.mark.parametrize("ch", "azAZ09")
def test_ascii_alnum(ch):
    assert is_ascii_alnum(ch)


@pytest.mark.parametrize("ch", ["가", "é", "٣", "²", "-", "_", " ", ""])
def test_not_ascii_alnum(ch):
    assert not is_ascii_alnum(ch)
