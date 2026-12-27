"""이메일. 도메인의 마지막 이름이 두 글자까지 보이면 확정한다(설계 5.2절).

왼쪽 경계를 요구하지 않는다. 아이디가 창보다 길면 앞 글자를 내보낸 뒤 남은 부분을 가린다.
"""

import re
import string

from garim.detectors.base import NO, WAIT, WINDOW, Answer, Open, Window
from garim.model import Kind, Policy

SCORE = 80

_ALNUM = string.ascii_letters + string.digits
_LOCAL_PUNCTUATION = "._%+-"
_TAIL = frozenset(_ALNUM + "-.")
# `git@host:org/repo`는 사람의 주소가 아니라 저장소 주소다.
_REPOSITORY_USER = "git"

# JSON의 `\n`에서 `n`까지 가리면 역슬래시만 남아 JSON이 깨진다.
_ESCAPE_LETTERS = frozenset("nrt")

_LOCAL = r"[0-9A-Za-z][0-9A-Za-z._%+-]*+"
_DOMAIN = r"[0-9A-Za-z][0-9A-Za-z-]*+(?:\.[0-9A-Za-z-]++)*"
_CONFIRMED = re.compile(rf"{_LOCAL}@{_DOMAIN}?\.[A-Za-z]{{2}}")
_UNFINISHED = re.compile(rf"{_LOCAL}(?:@(?:{_DOMAIN}\.?)?)?")
# `pkg@1.0.0-rc.beta`는 패키지 버전, `icon@2x.png`는 배율이 붙은 그림 파일이다.
# 두 글자에서 확정하므로 확장자도 앞 두 글자만 본다(png, jpg·jpeg, webp, gif, svg).
_NOT_A_DOMAIN = re.compile(r"@(?:v?[0-9]+\.[0-9]+\.[0-9]|[0-9](?:\.[0-9])?x\.(?:pn|jp|we|gi|sv))")
_LOCAL_BEFORE = re.compile(r"[0-9A-Za-z._%+-]*\Z")


class EmailDetector:
    kind = Kind.EMAIL
    first = frozenset(_ALNUM)

    def match(self, w: Window, policy: Policy) -> Answer:
        if w.text[0] in _ESCAPE_LETTERS and _ends_with_open_backslash(w.left):
            return NO
        confirmed = _CONFIRMED.match(w.text)
        if confirmed is None and not _UNFINISHED.fullmatch(w.text):
            return NO
        local, at, _ = w.text.partition("@")
        if at and _is_repository_user(w.left, local):
            return NO
        if at and _NOT_A_DOMAIN.match(w.text, len(local)):
            return NO
        if confirmed is not None:
            return Open(confirmed.end(), SCORE, "email", _TAIL)
        if len(w.text) < WINDOW:
            return NO if w.at_end else WAIT
        # 창이 찰 때까지 확정하지 못했다. `@`가 있으면 가리는 쪽을 고른다.
        # 끝의 마침표는 문장 부호일 수 있어 스캐너가 다음 글자를 보고 정한다.
        length = len(w.text.removesuffix("."))
        return Open(length, SCORE, "email", _TAIL) if at else NO


def _ends_with_open_backslash(left: str) -> bool:
    """`\\\\`는 역슬래시 글자 하나라서 다음 글자와 짝을 이루지 않는다."""
    return (len(left) - len(left.rstrip("\\"))) % 2 == 1


def _is_repository_user(left: str, local: str) -> bool:
    """아이디 중간에서 시작했을 수 있어 왼쪽에 이어진 글자까지 붙여서 본다."""
    if not _REPOSITORY_USER.endswith(local):
        return False
    whole = _LOCAL_BEFORE.search(left).group() + local
    return whole.lstrip(_LOCAL_PUNCTUATION) == _REPOSITORY_USER
