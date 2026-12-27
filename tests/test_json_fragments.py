"""도구 호출 인자처럼 JSON 문자열 안에 든 값."""

import json

import pytest

from garim import StreamMasker, mask
from tests.splits import two_splits


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("받는 분\n010-0000-0000", "받는 분\n[전화번호]"),
        ("주민번호\t900101-3000001", "주민번호\t[주민번호]"),
        ("메일\nuser@example.com", "메일\n[이메일]"),
        ("메일\r\nnami@example.com", "메일\r\n[이메일]"),
        ("키\n" + "sk-" + "a1" * 10, "키\n[비밀값]"),
        ("여권\nM00000001", "여권\n[여권번호]"),
    ],
)
def test_escaped_line_breaks_are_boundaries_and_json_stays_valid(value, expected):
    arguments = json.dumps({"memo": value}, ensure_ascii=False)

    for chunks in two_splits(arguments):
        masker = StreamMasker()
        masked = "".join([*(masker.feed(chunk).text for chunk in chunks), masker.finish().text])
        assert json.loads(masked) == {"memo": expected}


def test_a_word_ending_in_n_is_not_a_boundary():
    assert mask("version010-0000-0000").text == "version010-0000-0000"


def test_escaped_backslash_does_not_hide_the_first_letter():
    assert mask(r"C:\\nami@example.com").text == r"C:\\[이메일]"
