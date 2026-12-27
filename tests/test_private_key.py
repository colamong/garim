"""PEM 개인 키. 본문은 어떤 모양으로 와도 남지 않고, 닫는 줄 없이 끝나도 뒤의 글은 남는다."""

import json
import re
import string
import tracemalloc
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
@pytest.mark.parametrize(
    "after", ["This is an example", "OK.", "이제 됐나요?", "- 목록", "a=1", "{}", "x: 1"]
)
@pytest.mark.parametrize("padding", ["", "="])
def test_ordinary_line_ends_a_body_without_the_closing_line(line_break, after, padding):
    lines = [marker("BEGIN"), *body_lines(Random(4), padding=padding)]
    rest = f"{line_break}{after}{line_break}NEXT"

    check(line_break.join(lines) + rest, LABEL + rest)


@pytest.mark.parametrize("line_break", ["\n", r"\n"])
def test_padding_ends_a_body_without_the_closing_line(line_break):
    rest = line_break.join(["", "", "StatusOK", "a" * 64])

    check(line_break.join([marker("BEGIN"), *body_lines(Random(4))]) + rest, LABEL + rest)


def test_one_word_lines_are_a_body_until_an_ordinary_line():
    """본문의 짧은 줄과 구별할 수 없다. 새는 것보다 낫다."""
    check(f"{marker('BEGIN')}\naB3xyz\n" + "STATUS\n" * 100 + "후속", f"{LABEL}\n후속")


@pytest.mark.parametrize("line_break", ["\n", r"\n", "\r\n", " "])
def test_short_lines_anywhere_in_the_body(line_break):
    lines = ["A" * 64, "B" * 8, "C" * 8, "E" * 64, "F" * 3, "D" * 8 + "="]
    if line_break == " ":  # 한 줄에서는 짧은 낱말이 끼면 보통 글로 본다
        lines = ["A" * 64, "E" * 64, "D" * 8 + "="]
    text = line_break.join([marker("BEGIN"), *lines, marker("END"), "끝"])

    check(text, f"{LABEL}{line_break}끝")


def test_lines_of_any_length_with_a_closing_line():
    rng = Random(12)
    for _ in range(300):
        lines = ["".join(rng.choices(BASE64, k=rng.randint(1, 80))) for _ in range(8)]
        line_break = rng.choice(["\n", r"\n", "\r\n", "\n\n    "])
        text = line_break.join([marker("BEGIN"), *lines, marker("END"), "끝"])
        assert stream(random_splits(text, rng)) == f"{LABEL}{line_break}끝"


@pytest.mark.parametrize(
    ("before", "after"),
    [('    "', '\\n" +\n'), ("    '", "\\n'\n"), ("> ", "\n"), ('  "', '",\n')],
)
def test_short_lines_in_a_wrapped_body(before, after):
    lines = [marker("BEGIN"), "A" * 64, "B" * 8, "C" * 8, "D" * 8, marker("END")]
    masked = mask("".join(before + line + after for line in lines)).text

    assert not re.search("AA|BB|CC|DD", masked)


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


@pytest.mark.parametrize("separator", ['", "', '","', "', '", "','", '" + "', '",\t"'])
@pytest.mark.parametrize("last", ["gGcGvCVv", "DTzms=", r"DTzms\u003d"])
def test_body_does_not_leak_from_a_list_on_one_line(separator, last):
    lines = [marker("BEGIN", "OPENSSH "), "aB3x" * 17, last, marker("END", "OPENSSH ")]

    text = f"[{separator[0]}{separator.join(lines)}{separator[-1]}]"

    assert mask(text).text.count(LABEL) == 3
    assert last.removesuffix("=").removesuffix(r"\u003d") not in mask(text).text
    assert stream(list(text)) == mask(text).text


def test_body_does_not_leak_from_a_list_in_json_in_json():
    lines = [marker("BEGIN", "RSA "), "aB3x" * 16, "gGcGvCVv", marker("END", "RSA ")]
    arguments = json.dumps({"a": json.dumps(lines)})

    masked = mask(arguments).text
    assert stream(list(arguments)) == masked
    assert "gGcG" not in masked
    assert len(json.loads(json.loads(masked)["a"])) == len(lines)


@pytest.mark.parametrize("depth", [2, 3, 4])
def test_block_in_json_in_json(depth):
    """도구 호출의 인자가 든 요청을 통째로 JSON 로그로 남긴 모양."""

    def nested(value):
        for _ in range(depth):
            value = json.dumps({"key": value, "next": "ok"}, ensure_ascii=False)
        return value

    lines = [marker("BEGIN", "RSA "), "aB3x" * 16, "gGcGvCVv=", marker("END", "RSA ")]
    for line_break in ("\n", "\r\n"):
        text = nested(line_break.join(lines))
        check(text, nested(LABEL))
        for chunks in two_splits(text):
            assert stream(chunks) == nested(LABEL)


@pytest.mark.parametrize("indent", [None, 2])
def test_body_does_not_leak_from_lines_with_breaks_in_json_in_json(indent):
    lines = [marker("BEGIN"), "aB3x" * 16, "gGcGvCVv=", marker("END")]
    arguments = json.dumps({"a": json.dumps([line + "\n" for line in lines], indent=indent)})

    masked = mask(arguments).text
    assert "gGcG" not in masked
    json.loads(masked)
    for chunks in two_splits(arguments):
        assert stream(chunks) == masked


def test_text_after_a_marker_in_json_in_json_is_left_alone():
    for rest in ("\n다음 줄", "\n\n끝", "\r\n끝"):
        text = json.dumps(
            json.dumps(marker("BEGIN") + rest, ensure_ascii=False), ensure_ascii=False
        )
        check(text, text.replace(marker("BEGIN"), LABEL))


def test_body_after_a_header_on_the_line_of_the_marker_does_not_leak_from_a_list():
    text = json.dumps([f"{marker('BEGIN')} Comment: k {'aB3x' * 16}", "gGcGvCVv"])

    check(text, json.dumps([LABEL, LABEL], ensure_ascii=False))


@pytest.mark.parametrize(
    "after", ['", "utf8", "strict")', "', 'v2'] = parts", '" + "seoul" + "done"']
)
def test_strings_after_a_marker_without_a_body_are_left_alone(after):
    check(f"s.split({after[0]}{marker('BEGIN')}{after}", f"s.split({after[0]}{LABEL}{after}")


@pytest.mark.parametrize("name", ["Comment", "Version", "Content-Domain", "proc-type"])
def test_other_headers_on_the_line_of_the_marker(name):
    text = " ".join([marker("BEGIN"), f"{name}: k", "aB3x" * 3, "gGcGvCVv", marker("END")])

    check(f"{text}\n끝", f"{LABEL}\n끝")


@pytest.mark.parametrize("value", ["then a long paragraph. Second sentence.", "끝"])
def test_words_before_a_colon_on_the_line_of_the_marker_are_no_header(value):
    check(f"see {marker('BEGIN')} marker: {value}", f"see {LABEL} marker: {value}")


def test_encrypted_key_on_one_line():
    lines = [marker("BEGIN", "RSA "), *HEADERS[:2], *body_lines(Random(3)), marker("END", "RSA ")]

    check(" ".join(lines) + "\n끝", f"{LABEL}\n끝")


def test_block_right_after_a_letter():
    lines = [marker("BEGIN"), *body_lines(Random(10)), marker("END")]

    check("KEY" + "\n".join(lines), f"KEY{LABEL}")


def test_long_lines_do_not_leak_from_a_log():
    lines = [marker("BEGIN"), *HEADERS[:2], *body_lines(Random(11))]
    text = "".join(f"2026-12-28 09:00:00.000 INFO [worker-1] {line}\n" for line in lines)

    masked = mask(text).text
    assert stream(list(text)) == masked
    assert not any(line in masked for line in lines[3:-1])


@pytest.mark.parametrize("indent", [None, 2])
@pytest.mark.parametrize("body", ["\nabcd", "", "\n" + "aB3x" * 16])
@pytest.mark.parametrize(
    "after",
    [int("8" * 32), 12, True, False, None, 1.5, 1e300, -1, "ok", {"kid": 7, "alg": "RS256"}],
)
def test_values_after_a_broken_key_in_json(body, after, indent):
    for value in ([marker("BEGIN") + body, after], {"a": marker("BEGIN") + body, "b": after}):
        arguments = json.dumps(value, indent=indent)
        masked = mask(arguments, SECRET_ONLY).text
        first, second = json.loads(masked).values() if "a" in value else json.loads(masked)
        assert first == LABEL
        assert second == after or (second == LABEL and after == "ok")
        assert stream(list(arguments), SECRET_ONLY) == masked


def test_continued_body_never_starts_inside_an_escape():
    for line in [r"\u002F" * 40, r"3\u002B" * 40, r"\b\/" + "aB3x" * 8]:
        text = f'{{"key": "{marker("BEGIN")}\\n가 x: 1, {line}"}}'

        assert not re.search(r"\\u002B|\\u002F|aB3x", mask(text).text)
        for chunks in two_splits(text):
            json.loads(stream(chunks))


def test_values_after_a_closed_key_are_left_alone():
    block = "\n".join([marker("BEGIN"), *body_lines(Random(5)), marker("END")])
    value = {"key": block, "f" * 40: "e" * 40, "list": ["a" * 40]}

    check(json.dumps(value), json.dumps(value | {"key": LABEL}, ensure_ascii=False))


@pytest.mark.parametrize("escape", [r"\u002B", r"\u002b"])
def test_unicode_escapes_in_the_body(escape):
    """System.Text.Json은 `+`를, Gson은 `=`를 이렇게 적는다."""
    lines = ["+a+/" * 16, "/b++" * 16, "+/" * 8 + "=="]
    block = "\n".join([marker("BEGIN"), *lines, marker("END")])
    arguments = json.dumps({"key": block, "next": "ok"})
    arguments = arguments.replace("+", escape).replace("=", r"\u003d").replace("/", r"\u002F")

    check(arguments, json.dumps({"key": LABEL, "next": "ok"}, ensure_ascii=False))
    for chunks in two_splits(arguments):
        assert json.loads(stream(chunks))["key"] == LABEL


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


@pytest.mark.parametrize("piece", ["\\/", "aB3x\\n", "a", "user@example.com ", "\\u002b"])
def test_one_large_chunk_needs_little_extra_memory(piece):
    text = marker("BEGIN") + "\n" + piece * (1_000_000 // len(piece))
    masker = StreamMasker()
    tracemalloc.start()
    result = masker.feed(text)
    size, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert len(result.text) < len(text)
    assert peak - size < 4 * size + 2_000_000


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
