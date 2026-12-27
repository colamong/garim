"""도구 호출 인자처럼 JSON 문자열 안에 든 값."""

import json
from random import Random

import pytest

from garim import Kind, Policy, StreamMasker, mask
from tests.splits import random_splits, two_splits
from tests.texts import random_text


def stream(chunks, policy=Policy()):
    masker = StreamMasker(policy)
    return "".join([*(masker.feed(chunk).text for chunk in chunks), masker.finish().text])


@pytest.mark.parametrize("ensure_ascii", [False, True])
@pytest.mark.parametrize("before", list('\n\r\t\b\f"\\/\x01한😀'))
@pytest.mark.parametrize(
    ("value", "label"),
    [
        ("010-0000-0000", "[전화번호]"),
        ("900101-3000001", "[주민번호]"),
        ("user@example.com", "[이메일]"),
        ("nbfrtu00@example.com", "[이메일]"),
        ("sk-" + "a1" * 10, "[비밀값]"),
        ("M000A0001", "[여권번호]"),
        ("4111-1111-1111-1111", "[카드번호]"),
        ("192.168.0.1", "[사설IP]"),
    ],
)
def test_value_right_after_an_escape(value, label, before, ensure_ascii):
    arguments = json.dumps({"memo": f"글{before}{value}{before}"}, ensure_ascii=ensure_ascii)

    for chunks in two_splits(arguments):
        assert json.loads(stream(chunks)) == {"memo": f"글{before}{label}{before}"}


ODD_PIECES = [*'\n\r\t\b\f"\\/\x01한😀{}[]:,', "\\n", "\\u", "u0041", "-----BEGIN PRIVATE KEY-----"]


# 가리지 않을 값. 숫자로 적은 전화번호 같은 값은 가리면 JSON이 깨진다(README).
PLAIN_VALUES = [int("8" * 32), int("9" * 70), 1.5, -3, 1e-300, True, False, None, [], {"k": 0}]
# System.Text.Json과 Gson이 적는 방식
UNICODE_ESCAPES = {"+": r"\u002B", "=": r"\u003d", "/": r"\u002F", "@": r"\u0040"}


def test_masked_json_is_still_json():
    rng = Random(9)
    strict = Policy(thresholds=dict.fromkeys(Kind, 0))
    for _ in range(3000):
        texts = [
            "".join(
                rng.choice([random_text(rng), rng.choice(ODD_PIECES), rng.choice(ODD_PIECES)])
                for _ in range(rng.randint(1, 6))
            )
            for _ in range(2)
        ]
        plain = [rng.choice(PLAIN_VALUES) for _ in range(3)]
        value = rng.choice(
            [
                {"a": texts[0], "n": plain[0], "b": texts[1], "m": plain[1]},
                [texts[0], *plain, texts[1], plain[0]],
                {texts[0]: {"c": [plain[0], texts[1], plain[1]]}},
            ]
        )
        arguments = json.dumps(value, ensure_ascii=rng.random() < 0.5, indent=rng.choice([None, 2]))
        for character, escape in UNICODE_ESCAPES.items():
            if rng.random() < 0.3:
                arguments = arguments.replace(character, escape)
        for policy in (Policy(), strict):
            masked = mask(arguments, policy).text
            json.loads(masked)
            assert stream(random_splits(arguments, rng), policy) == masked


def test_every_two_way_split_of_escaped_text():
    rng = Random(10)
    for _ in range(60):
        text = rng.choice(ODD_PIECES) + random_text(rng)[:60] + rng.choice(ODD_PIECES)
        arguments = json.dumps(text, ensure_ascii=rng.random() < 0.5)
        masked = mask(arguments).text
        for chunks in two_splits(arguments):
            assert stream(chunks) == masked


def test_escaped_plus_inside_a_value():
    for text, expected in [
        (r'"user\u002Btag@example.com"', '"[이메일]"'),
        (r'"\u002btag@example.com"', r'"\u002b[이메일]"'),
        (r'"\u002B82 10-0000-0000"', '"[전화번호]"'),
        (r'"\n\u002B821000000000"', r'"\n[전화번호]"'),
        (r'"a\u003db@example.com"', r'"a\u003d[이메일]"'),
    ]:
        for chunks in [[text], *two_splits(text)]:
            assert stream(chunks) == expected
            json.loads(expected)


def test_a_word_ending_in_n_is_not_a_boundary():
    assert mask("version010-0000-0000").text == "version010-0000-0000"


def test_escaped_backslash_does_not_hide_the_first_letter():
    assert mask(r"C:\\nami@example.com").text == r"C:\\[이메일]"
