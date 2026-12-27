from random import Random

import pytest

from garim import Kind, Masked, Policy, StreamMasker, mask, scan
from tests import fakes

LABEL = "[비밀값]"
SECRET_ONLY = Policy(kinds=frozenset({Kind.SECRET}))
AWS_NAMES = [name for name in fakes.NAMES if name.startswith("aws")]
OPEN_NAMES = [name for name in fakes.NAMES if name not in AWS_NAMES]


def one_by_one(text, policy=SECRET_ONLY):
    masker = StreamMasker(policy)
    outputs = [masker.feed(ch) for ch in text] + [masker.finish()]
    return Masked(
        "".join(output.text for output in outputs),
        tuple(finding for output in outputs for finding in output.findings),
    )


@pytest.mark.parametrize("name", fakes.NAMES)
def test_masked_at_the_minimum_length_but_not_below(name):
    rng = Random(1)
    head, _, minimum, rule = fakes.SHAPES[name]
    value = fakes.secret(name, rng)

    result = mask(f"키는 {value}입니다")

    assert result.text == f"키는 {LABEL}입니다"
    (finding,) = result.findings
    assert (finding.kind, finding.score, finding.rule) == (Kind.SECRET, 90, f"secret.{rule}")
    assert (finding.start, finding.end) == (3, 3 + len(head) + minimum)
    assert scan(value[:-1], SECRET_ONLY) == ()


@pytest.mark.parametrize("name", OPEN_NAMES)
def test_long_value_is_masked_to_its_end(name):
    value = fakes.secret(name, Random(2)) + "aB9_-" * 60

    for result in (mask(f"{value} 끝", SECRET_ONLY), one_by_one(f"{value} 끝")):
        assert result.text == f"{LABEL} 끝"
        assert [(f.start, f.end) for f in result.findings] == [(0, len(value))]


@pytest.mark.parametrize("name", OPEN_NAMES)
def test_label_is_released_as_soon_as_the_minimum_is_seen(name):
    masker = StreamMasker(SECRET_ONLY)

    assert masker.feed(fakes.secret(name, Random(3))).text == LABEL
    assert masker.held == 0


@pytest.mark.parametrize("name", AWS_NAMES)
def test_aws_key_needs_an_edge_on_the_right(name):
    value = fakes.secret(name, Random(4))

    assert mask(value + "A", SECRET_ONLY).text == value + "A"
    assert mask(value + "a", SECRET_ONLY).text == value + "a"
    assert mask(value + "_x", SECRET_ONLY).text == LABEL + "_x"


@pytest.mark.parametrize("name", fakes.NAMES)
def test_letter_or_digit_on_the_left_is_not_a_secret(name):
    value = fakes.secret(name, Random(5))

    for before in "a9Z":
        assert mask(before + value, SECRET_ONLY).text == before + value
    for before in ("=", '"', "_", "-", "가"):
        assert mask(before + value, SECRET_ONLY).text == before + LABEL


def test_every_part_of_a_jwt_is_masked():
    value = fakes.jwt(Random(6))

    for text, expected in (
        (f"Bearer {value}", f"Bearer {LABEL}"),
        (f"{value}. 다음", f"{LABEL}. 다음"),
        (f"{value}...", f"{LABEL}..."),
    ):
        assert mask(text, SECRET_ONLY).text == expected
        assert one_by_one(text).text == expected


def test_dot_ends_other_secrets():
    value = fakes.secret("openai", Random(7))

    assert mask(f"{value}.example", SECRET_ONLY).text == f"{LABEL}.example"


@pytest.mark.parametrize(
    "text",
    [
        "sk-this-is-a-long-css-class-name",
        "sk-" + "a" * 19 + "-" + "b" * 10,
        "0123456789abcdef" * 2 + "01234567",
        "123e4567-e89b-12d3-a456-426614174000",
        "AKIA" + "a" * 16,
        "AKIA" + "1" * 16,
        "ghx_" + "a" * 36,
        "ghp_" + "a" * 20 + "-" + "a" * 20,
        "xoxz-" + "1" * 12,
        "xapp-A-" + "1" * 12,
        "eyJ",
    ],
)
def test_not_a_secret(text):
    assert mask(text, SECRET_ONLY).text == text


def test_value_never_appears_in_findings():
    value = fakes.secret("anthropic", Random(8))

    assert value not in repr(mask(value))


def pem(name: str, body: str, line_break: str) -> str:
    """개인 키 모양. 저장소에 완성된 모양을 두지 않으려고 나눠 만든다."""
    kind = f"{name} PRIVATE KEY".strip()
    return line_break.join([f"-----BEGIN {kind}-----", *[body] * 25, f"-----END {kind}-----"])


@pytest.mark.parametrize("name", ["", "RSA", "EC", "DSA", "OPENSSH", "ENCRYPTED"])
@pytest.mark.parametrize("line_break", ["\n", "\r\n", r"\n"])
def test_private_key_body_is_masked(name, line_break):
    body = "aB3+/" * 12 + "xyz="
    text = f"키:\n{pem(name, body, line_break)}\n끝"

    result = mask(text, SECRET_ONLY)

    assert result == one_by_one(text)
    assert result.text.startswith(f"키:\n{LABEL}")
    assert result.text.endswith("PRIVATE KEY-----\n끝")
    assert "aB3" not in result.text
    assert [finding.rule for finding in result.findings] == ["secret.private_key"]


def test_public_key_and_rules_are_not_secrets():
    for text in ("-----BEGIN PUBLIC KEY-----\nMIIB", "-----\n|---|---|", "-----BEGIN CERTIFICATE"):
        assert mask(text, SECRET_ONLY).text == text
