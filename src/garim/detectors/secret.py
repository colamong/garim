"""비밀값. 접두와 최소 길이가 맞으면 값이 끝나기 전에 확정한다.

접두와 최소 길이는 gitleaks 공개 규칙(MIT, github.com/gitleaks/gitleaks
config/gitleaks.toml)에서 확인하고, 형식이 조금 바뀌어도 잡도록 길이를 느슨하게 잡았다.
"""

import re
import string

from garim.chars import is_ascii_alnum
from garim.detectors import private_key
from garim.detectors.base import (
    NO,
    WAIT,
    Answer,
    CharacterTail,
    Hit,
    Open,
    Shape,
    Window,
    full,
    prefix,
)
from garim.model import Kind, Policy

SCORE = 90

ALNUM = "[0-9A-Za-z]"
URL_SAFE = "[0-9A-Za-z_-]"
_URL_SAFE_CHARACTERS = frozenset(string.ascii_letters + string.digits + "_-")
_TAIL = CharacterTail(_URL_SAFE_CHARACTERS)
_JWT_TAIL = CharacterTail(_URL_SAFE_CHARACTERS | {"."})

_AWS = "aws"
_JWT = "jwt"
_PRIVATE_KEY = "private_key"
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
    _PRIVATE_KEY: private_key.marker("BEGIN"),
}
_FULL = re.compile("|".join(f"(?P<{name}>{full(shape)})" for name, shape in _SHAPES.items()))
_PREFIX = re.compile("|".join(prefix(shape) for shape in _SHAPES.values()))
_FIRST = frozenset("Aegsx-")
_PRIVATE_KEY_RULE = f"secret.{_PRIVATE_KEY}"


class SecretDetector:
    kind = Kind.SECRET
    first = _FIRST | private_key.BODY_CHARACTERS

    def match(self, w: Window, policy: Policy) -> Answer:
        if isinstance(w.prev_tail, private_key.PrivateKeyTail) and not w.prev_tail.is_complete:
            has_body = w.prev_tail.has_body or w.prev_tail.has_one_line_header
            continued = private_key.match_continued(w, has_body=has_body)
            if continued is WAIT:
                return WAIT
            if continued is not NO:
                tail = private_key.PrivateKeyTail(continued=True)
                return Open(continued, SCORE, _PRIVATE_KEY_RULE, tail)
        # 개인 키의 여는 줄은 앞 글자와 붙어 있어도 여는 줄이다.
        if w.text[0] not in _FIRST or (w.text[0] != "-" and is_ascii_alnum(w.left[-1:])):
            return NO
        found = _FULL.match(w.text)
        if found is None:
            return WAIT if not w.at_end and _PREFIX.fullmatch(w.text) else NO
        length, name = found.end(), found.lastgroup
        if name == _PRIVATE_KEY:
            return Open(length, SCORE, _PRIVATE_KEY_RULE, private_key.PrivateKeyTail())
        if name != _AWS:
            return Open(length, SCORE, f"secret.{name}", _JWT_TAIL if name == _JWT else _TAIL)
        # AWS 접근 키는 길이가 정해져 있어 오른쪽 경계까지 본다.
        after = w.text[length : length + 1]
        if not after and not w.at_end:
            return WAIT
        return NO if is_ascii_alnum(after) else Hit(length, SCORE, f"secret.{name}")
