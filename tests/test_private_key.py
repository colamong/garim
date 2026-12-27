"""PEM 개인 키. 본문은 어떤 모양으로 와도 남지 않고, 닫는 줄 없이 끝나도 뒤의 글은 남는다."""

import json
import re
import string
from random import Random

import pytest

from garim import Kind, Policy, StreamMasker, mask
from tests.splits import random_splits, two_splits

LABEL = "[비밀값]"
SECRET_ONLY = Policy(kinds=frozenset({Kind.SECRET}))
BASE64 = string.ascii_letters + string.digits + "+/"
HEADERS = ["Proc-Type: 4,ENCRYPTED", "DEK-Info: AES-128-CBC,ABCD0123", ""]
NAMES = ["", "RSA ", "EC ", "DSA ", "OPENSSH ", "ENCRYPTED "]


def marker(word, name=""):
    """저장소에 완성된 모양을 두지 않으려고 나눠 만든다."""
    return f"-----{word} {name}PRIVATE" + " KEY-----"


def body_lines(rng, width=64, lines=12, padding="="):
    last = "".join(rng.choices(BASE64, k=rng.randint(2, width - 3))) + padding
    return ["".join(rng.choices(BASE64, k=width)) for _ in range(lines)] + [last]


def stream(chunks, policy=Policy()):
    masker = StreamMasker(policy)
    output = ""
    for chunk in chunks:
        output += masker.feed(chunk).text
        assert masker.held <= 64
    return output + masker.finish().text


def check(text, expected):
    assert mask(text).text == expected
    assert stream(list(text)) == expected
    rng = Random(len(text))
    for _ in range(30):
        assert stream(random_splits(text, rng)) == expected


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("headers", [[], HEADERS])
@pytest.mark.parametrize("line_break", ["\n", "\r\n", r"\n", r"\r\n", "\n    ", "\n\n", " \n"])
def test_whole_block_becomes_one_label(name, headers, line_break):
    lines = [marker("BEGIN", name), *headers, *body_lines(Random(1)), marker("END", name)]

    check(f"키:\n{line_break.join(lines)}\n끝", f"키:\n{LABEL}\n끝")


@pytest.mark.parametrize("width", [16, 48, 64, 70, 76, 700])
@pytest.mark.parametrize("padding", ["", "=", "=="])
def test_line_width_and_padding(width, padding):
    lines = body_lines(Random(width), width, 5, padding)

    check("\n".join([marker("BEGIN"), *lines, marker("END"), "NEXT"]), f"{LABEL}\nNEXT")


@pytest.mark.parametrize("separator", ["", " "])
def test_block_on_one_line(separator):
    lines = body_lines(Random(2))

    check(separator.join([marker("BEGIN"), *lines, marker("END")]) + " 끝", f"{LABEL} 끝")


def test_blanks_inside_the_body():
    rng = Random(3)
    lines = [" ".join([line[:30], line[30:]]) for line in body_lines(rng)[:-1]]

    check("\n".join([marker("BEGIN"), *lines, "abc=", marker("END")]) + "\n끝", f"{LABEL}\n끝")


@pytest.mark.parametrize("line_break", ["\n", r"\n"])
@pytest.mark.parametrize("after", ["StatusOK", "NEXT", "이제 됐나요?", "- 목록", "", "a=1"])
def test_text_after_the_last_line_survives_without_the_closing_line(line_break, after):
    for padding in ("=", ""):
        lines = [marker("BEGIN"), *body_lines(Random(4), padding=padding)]
        rest = f"{line_break}{after}{line_break}NEXT"
        check(line_break.join(lines) + rest, LABEL + rest)


def test_short_body_from_the_review():
    check(f"{marker('BEGIN')}\naB3+/xyz=\nStatusOK\nNEXT", f"{LABEL}\nStatusOK\nNEXT")
    arguments = json.dumps({"v": f'{marker("BEGIN", "RSA ")}\naB3+/xyz=\n"ok"'})
    assert json.loads(mask(arguments).text) == {"v": f'{LABEL}\n"ok"'}


def test_escaped_slash_in_the_body():
    text = "\n".join([marker("BEGIN"), *body_lines(Random(5)), marker("END")])
    arguments = json.dumps({"key": text, "next": "ok"}).replace("/", r"\/")

    check(arguments, json.dumps({"key": LABEL, "next": "ok"}, ensure_ascii=False))


@pytest.mark.parametrize(
    ("before", "after"),
    [('    "', '\\n" +\n'), ("    '", "\\n'\n"), ("> ", "\n"), ("# ", "\n"), ('  "', '",\n')],
)
def test_body_does_not_leak_when_every_line_is_wrapped(before, after):
    """소스 코드의 문자열 이어 붙이기와 인용문."""
    lines = body_lines(Random(6), padding="")
    text = "".join(before + line + after for line in [marker("BEGIN"), *lines, marker("END")])

    masked = mask(text).text
    assert stream(list(text)) == masked
    left = re.sub(r"\[비밀값\]|-----END PRIVATE KEY-----", "", masked)
    assert not re.search("[0-9A-Za-z]", left.replace("\\n", ""))


def test_block_right_after_a_letter():
    lines = [marker("BEGIN"), *body_lines(Random(10)), marker("END")]

    check("KEY" + "\n".join(lines), f"KEY{LABEL}")


def test_long_lines_do_not_leak_from_a_log():
    lines = [marker("BEGIN"), *body_lines(Random(11))]
    text = "".join(f"2026-12-28 09:00:00.000 INFO [worker-1] {line}\n" for line in lines)

    masked = mask(text).text
    assert stream(list(text)) == masked
    assert not any(line in masked for line in lines[:-1])


def test_value_ends_with_the_json_string():
    arguments = json.dumps({"a": f"{marker('BEGIN')}\nabcd", "b" * 40: "ok"})

    check(
        arguments,
        json.dumps({"a": LABEL, "b" * 40: "ok"}, ensure_ascii=False).replace(
            '"' + "b" * 40, f'"{LABEL}'
        ),
    )


def test_marker_mentioned_in_prose():
    for rest in (
        "로 시작합니다.",
        " 다음 줄부터 본문입니다.",
        "`은 여는 줄입니다",
        " is the first line",
    ):
        check(marker("BEGIN") + rest, LABEL + rest)


def test_body_is_not_kept():
    """왼쪽 문맥 32자와 붙잡은 64자 말고는 본문이 객체에 남지 않는다."""
    masker = StreamMasker()
    line = "".join(Random(9).choices(BASE64, k=64)) + "\n"
    masker.feed(marker("BEGIN") + "\n" + line * 50)

    assert masker.held <= 64
    assert sum(len(value) for value in vars(masker).values() if isinstance(value, str)) <= 160


def test_every_two_way_split():
    lines = [marker("BEGIN", "RSA "), *HEADERS, *body_lines(Random(7), lines=2)]
    for text in (
        "\n".join([*lines, marker("END", "RSA "), "끝"]),
        r"\n".join([*lines, "OK", "끝"]),
    ):
        masked = mask(text).text
        for chunks in two_splits(text):
            assert stream(chunks) == masked


def test_continued_body_that_starts_with_an_escaped_slash():
    check(marker("BEGIN") + ",\\/" + "aB3x" * 8, f"{LABEL},{LABEL}")


def test_long_padding_split_anywhere():
    text = marker("BEGIN") + "\nabc" + "=" * 200 + "\nOK"

    assert mask(text).text == f"{LABEL}\nOK"
    for chunks in two_splits(text):
        assert stream(chunks) == f"{LABEL}\nOK"


def test_random_blocks_and_splits():
    rng = Random(8)
    glue = [
        "\n",
        "\r\n",
        r"\n",
        " ",
        "",
        "=",
        '"',
        ":",
        "-",
        "가",
        "OK",
        "Name: x",
        '", "',
        "\\",
        "> ",
    ]
    for _ in range(4000):
        lines = body_lines(rng, rng.choice([5, 40, 64]), rng.randint(0, 3), rng.choice(["", "="]))
        parts = [marker("BEGIN", rng.choice(NAMES)), *lines, marker("END")[: rng.randint(0, 25)]]
        text = "".join(part + "".join(rng.choices(glue, k=rng.randint(0, 3))) for part in parts)
        assert stream(random_splits(text, rng), SECRET_ONLY) == mask(text, SECRET_ONLY).text
