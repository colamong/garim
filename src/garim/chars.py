"""판정에 쓰는 1:1 글자 바꾸기와 경계 판정. 글자 수를 바꾸지 않아 원문 위치가 유지된다."""

import re
from collections import deque

_FULLWIDTH_OFFSET = 0xFEE0
_FULLWIDTH_ALNUM = (*range(0xFF10, 0xFF1A), *range(0xFF21, 0xFF3B), *range(0xFF41, 0xFF5B))
# 하이픈·대시 6종(U+2010~U+2015), 빼기 기호, 전각 하이픈
_HYPHENS = (*range(0x2010, 0x2016), 0x2212, 0xFF0D)
# 줄바꿈 없는 공백, 숫자 폭 공백, 좁은 줄바꿈 없는 공백, 전각 공백
_SPACES = (0x00A0, 0x2007, 0x202F, 0x3000)

_TABLE = {
    **{code: code - _FULLWIDTH_OFFSET for code in _FULLWIDTH_ALNUM},
    **dict.fromkeys(_HYPHENS, ord("-")),
    **dict.fromkeys(_SPACES, ord(" ")),
}


# JSON 이스케이프 하나. 아직 덜 온 앞부분에도 맞는다.
_ESCAPE = re.compile(r"\\(?:u[0-9A-Fa-f]{0,4}|[\"\\/bfnrt])?")
_UNICODE_ESCAPE_LENGTH = 6
# 이스케이프를 이루는 글자 자리를 채운다. 어떤 값에도 들어가지 않는 글자다.
FILLER = "\0"
UNICODE_ESCAPE_START = FILLER * (_UNICODE_ESCAPE_LENGTH - 1)
# `\u002B`의 마지막 글자. `+`로 바꾸면 거기서 시작하는 전화번호가 이스케이프를 자른다.
ESCAPED_PLUS = "\1"
_UNICODE_ESCAPED_LETTERS = {"002b": ESCAPED_PLUS, "002f": "/", "003d": "="}
_ESCAPED_LETTERS = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\", "/": "/"}


class Normalizer:
    """전각 영문·숫자, 하이픈류, 줄바꿈 없는 공백을 ASCII로 바꾼다. 길이는 그대로다.

    JSON 이스케이프(`\\n`, `\\u0041`)는 값에 들어갈 수 없는 글자로 바꾼다. 그래서 어느 항목도
    이스케이프의 일부만 가리지 못한다. 값 중간에 올 수 있는 `+`, `/`, `=`는 마지막 글자에
    남긴다. 앞부분만 와도 같은 글자로 바뀌므로 기다리지 않는다.
    """

    def __init__(self) -> None:
        self._unfinished = ""  # 조각 끝에서 끊긴 이스케이프

    def feed(self, chunk: str) -> str:
        if self._unfinished or "\\" in chunk:
            seen = len(self._unfinished)
            text = self._unfinished + chunk
            self._unfinished = _unfinished_escape(text)
            chunk = _ESCAPE.sub(_hide_escape, text)[seen:]
        return chunk if chunk.isascii() else chunk.translate(_TABLE)

    def clear(self) -> None:
        self._unfinished = ""


def _unfinished_escape(text: str) -> str:
    """`text` 끝에서 끊겨 다음 조각의 글자까지 이어질 수 있는 이스케이프."""
    last = deque(_ESCAPE.finditer(text), maxlen=1)
    if not last or last[0].end() < len(text):
        return ""
    escape = last[0].group()
    is_open = escape.startswith("\\u") and len(escape) < _UNICODE_ESCAPE_LENGTH
    return escape if is_open or escape == "\\" else ""


def _hide_escape(escape: re.Match[str]) -> str:
    text = escape.group()
    if len(text) == _UNICODE_ESCAPE_LENGTH:
        return UNICODE_ESCAPE_START + _UNICODE_ESCAPED_LETTERS.get(text[2:].lower(), FILLER)
    if len(text) != 2:
        return FILLER * len(text)
    return FILLER + _ESCAPED_LETTERS.get(text[1], FILLER)


def is_ascii_alnum(ch: str) -> bool:
    return ch.isascii() and ch.isalnum()
