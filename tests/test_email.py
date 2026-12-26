from random import Random

import pytest

from garim import Kind, Masked, StreamMasker, mask, scan
from garim.detectors.base import WINDOW
from tests import fakes

LABEL = "[이메일]"


def stream(text, size=1):
    masker = StreamMasker()
    outputs = []
    for start in range(0, len(text), size):
        outputs.append(masker.feed(text[start : start + size]))
        assert masker.held <= WINDOW
    outputs.append(masker.finish())
    return Masked(
        "".join(output.text for output in outputs),
        tuple(finding for output in outputs for finding in output.findings),
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("user@example.com입니다", f"{LABEL}입니다"),
        ("user@example.com.", f"{LABEL}."),
        ("user@example.com...", f"{LABEL}..."),
        ("user@example.com, a_b@example.com", f"{LABEL}, {LABEL}"),
        ("user+tag@mail.example.co.kr", LABEL),
        ("a.b-c%d@sub-domain.example.com", LABEL),
        ("<user@example.com>", f"<{LABEL}>"),
        ("mailto:user@example.com?subject=x", f"mailto:{LABEL}?subject=x"),
        ('{"email":"user@example.com"}', f'{{"email":"{LABEL}"}}'),
        ("**user@example.com**", f"**{LABEL}**"),
        ("메일user@example.com", f"메일{LABEL}"),
        ("_user@example.com_", f"_{LABEL}_"),
        ("ｕｓｅｒ@example.com", LABEL),
        ("010-0000-0000@example.com", LABEL),
        ("digit@example.com", LABEL),
        ("my.git@example.com", LABEL),
        ("user@1.example.com", LABEL),
        ("user@2x.example.com", LABEL),
        ("user@v2.example.com", LABEL),
    ],
)
def test_masked(text, expected):
    assert mask(text).text == expected
    assert stream(text) == mask(text)


def test_kind_score_and_rule():
    (finding,) = scan("user@example.com")

    assert (finding.kind, finding.score, finding.rule) == (Kind.EMAIL, 80, "email")
    assert (finding.start, finding.end) == (0, 16)


@pytest.mark.parametrize(
    "text",
    [
        "@mention",
        "안녕 @mention 님",
        "pkg@1.2.3",
        "pkg@1.2.3-beta.1",
        "user@localhost",
        "user@localhost.",
        "user@example.c",
        "user@.example.com",
        "user@example..com",
        "user @example.com",
        "user@@example.com",
        "git@example.com:org/repo",
        "git@example.com",
        "ssh://git@example.com/org/repo",
        "(git@example.com:org/repo)",
        "_git@example.com:org/repo_",
        "pkg@1.0.0-rc.beta",
        "pkg@19.0.0-canary.ab12cd34",
        "@scope/pkg@v2.10.3-next.final 설치",
        "icon@2x.png",
        "logo-dark@3x.webp",
        "icon@1.5x.png을 넣어 주세요",
    ],
)
def test_not_an_email(text):
    assert mask(text).text == text
    assert stream(text).text == text


def test_long_local_part_leaves_only_its_first_characters():
    text = "a" * 64 + "@example.com 끝"

    for result in (mask(text), stream(text), stream(text, 7)):
        assert "@" not in result.text
        assert "example" not in result.text
        assert result.text.strip("a") == f"{LABEL} 끝"


@pytest.mark.parametrize(
    "domain",
    [
        ("sub." * 47 + "example.com"),
        ("b" * 60 + "." + "c" * 60 + "." + "d" * 60 + ".example.com"),
    ],
)
def test_long_domain_is_masked_to_its_end(domain):
    text = f"user@{domain}. 끝"

    for result in (mask(text), stream(text), stream(text, 7)):
        assert result.text == f"{LABEL}. 끝"
        assert [(f.start, f.end) for f in result.findings] == [(0, len(text) - 3)]


@pytest.mark.parametrize("filler", range(50, 64))
def test_unconfirmed_address_filling_the_window(filler):
    """64자 안에서 확정하지 못해도 `@`가 보이면 가린다. 문장 끝 마침표는 남긴다."""
    text = "user@" + "b" * filler + ".com. 끝"

    for result in (mask(text), stream(text)):
        assert result.text == f"{LABEL}. 끝"


def test_full_stop_at_the_edge_of_the_window_is_kept():
    address = "user@" + "b" * (WINDOW - len("user@") - 1)

    for result in (mask(f"{address}. 끝"), stream(f"{address}. 끝")):
        assert result.text == f"{LABEL}. 끝"


def test_label_is_released_when_the_domain_is_recognised():
    masker = StreamMasker()

    assert masker.feed("user@example.c").text == ""
    assert masker.feed("o").text == LABEL
    assert masker.held == 0


def test_secret_wins_at_the_same_start():
    value = fakes.secret("aws_akia", Random(1))

    assert mask(f"{value}@example.com").text == "[비밀값]@example.com"
    assert stream(f"{value}@example.com").text == "[비밀값]@example.com"
