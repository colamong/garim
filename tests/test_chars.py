import random
import sys

import pytest

from garim.chars import is_ascii_alnum, normalize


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


@pytest.mark.parametrize("ch", "azAZ09")
def test_ascii_alnum(ch):
    assert is_ascii_alnum(ch)


@pytest.mark.parametrize("ch", ["가", "é", "٣", "²", "-", "_", " ", ""])
def test_not_ascii_alnum(ch):
    assert not is_ascii_alnum(ch)
