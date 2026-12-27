"""비밀값. 접두와 최소 길이가 맞으면 값이 끝나기 전에 확정한다.

접두와 최소 길이는 gitleaks 공개 규칙(MIT, github.com/gitleaks/gitleaks
config/gitleaks.toml)에서 확인하고, 형식이 조금 바뀌어도 잡도록 길이를 느슨하게 잡았다.
"""

import re
import string

from garim.chars import is_ascii_alnum
from garim.detectors.base import (
    NO,
    WAIT,
    Answer,
    Hit,
    Open,
    Shape,
    Window,
    full,
    inside_word,
    prefix,
)
from garim.model import Kind, Policy

SCORE = 90

ALNUM = "[0-9A-Za-z]"
URL_SAFE = "[0-9A-Za-z_-]"
_TAIL = frozenset(string.ascii_letters + string.digits + "_-")
_JWT_TAIL = _TAIL | {"."}
# 줄바꿈이 JSON 안에서 `\n`으로 적힌 키도 끝까지 버린다.
_PEM_TAIL = frozenset(string.ascii_letters + string.digits + "+/=-\\\r\n")

_AWS = "aws"
_JWT = "jwt"
_PEM = "private_key"
_SHAPES: dict[str, Shape] = {
    _AWS: ["A", [["K", "I", "A"], ["S", "I", "A"], ["B", "I", "A"], ["C", "C", "A"]]]
    + ["[A-Z2-7]"] * 16,
    "github": [
        "g",
        [
            ["h", "[pousr]", "_", *[ALNUM] * 36],
            [*"ithub_pat_", *["[0-9A-Za-z_]"] * 30],
        ],
    ],
    "openai": [
        *"sk-",
        [
            [ALNUM] * 20,
            *([*head, *[URL_SAFE] * 20] for head in ("proj-", "svcacct-", "admin-")),
        ],
    ],
    "anthropic": [*"sk-ant-", *[URL_SAFE] * 20],
    "google": [*"AIza", *[URL_SAFE] * 35],
    "slack": [
        "x",
        [["o", "x", "[abeoprs]", "-"], [*"app-", "[0-9]", "-"]],
        *["[0-9A-Za-z-]"] * 10,
    ],
    # 첫 점이 64자 밖에 있을 수 있어 점을 기다리지 않는다.
    _JWT: [*"eyJ", *[URL_SAFE] * 20],
    _PEM: [
        *"-----BEGIN ",
        [*([*name] for name in ("RSA ", "EC ", "DSA ", "OPENSSH ", "ENCRYPTED ")), []],
        *"PRIVATE KEY-----",
    ],
}
_LONG_TAILS = {_JWT: _JWT_TAIL, _PEM: _PEM_TAIL}
_FULL = re.compile("|".join(f"(?P<{name}>{full(shape)})" for name, shape in _SHAPES.items()))
_PREFIX = re.compile("|".join(prefix(shape) for shape in _SHAPES.values()))


class SecretDetector:
    kind = Kind.SECRET
    first = frozenset("Aegsx-")

    def match(self, w: Window, policy: Policy) -> Answer:
        if inside_word(w.left):
            return NO
        found = _FULL.match(w.text)
        if found is None:
            return WAIT if not w.at_end and _PREFIX.fullmatch(w.text) else NO
        length, name = found.end(), found.lastgroup
        if name != _AWS:
            return Open(length, SCORE, f"secret.{name}", _LONG_TAILS.get(name, _TAIL))
        # AWS 접근 키는 길이가 정해져 있어 오른쪽 경계까지 본다.
        after = w.text[length : length + 1]
        if not after and not w.at_end:
            return WAIT
        return NO if is_ascii_alnum(after) else Hit(length, SCORE, f"secret.{name}")
