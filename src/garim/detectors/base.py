"""스캐너와 검출기 사이의 약속, 숫자 항목이 함께 쓰는 모양 판정."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import NamedTuple, Protocol

from garim.chars import is_ascii_alnum
from garim.model import Kind, Policy

LEFT_CONTEXT = 32
WINDOW = 64


class Tail(Protocol):
    """접두 확정 뒤에 이어지는 글자를 건너뛴다."""

    def skip(self, text: str, pos: int, final: bool) -> tuple[int, bool]:
        """건너뛴 위치와 값이 끝났는지를 돌려준다.

        더 봐야 알 수 있으면 64자보다 적게 남기고 멈춘다.
        """
        ...


class Window(NamedTuple):
    """검출기가 볼 수 있는 전부. 글자 바꾸기가 끝난 상태다."""

    left: str
    text: str
    at_end: bool
    prev_kind: Kind | None
    prev_tail: Tail | None
    prev_gap: int | None


class Undecided(Enum):
    NO = "no"
    WAIT = "wait"


NO = Undecided.NO
WAIT = Undecided.WAIT


class CharacterTail:
    """정해진 글자가 이어지는 동안 값으로 본다.

    `.`은 다음 글자가 `.`이 아닌 값의 글자일 때만 넣는다.
    """

    def __init__(self, characters: frozenset[str]) -> None:
        self._has_dot = "." in characters
        others = re.escape("".join(sorted(characters - {"."})))
        self._run = re.compile(f"[{others}]*+")

    def skip(self, text: str, pos: int, final: bool) -> tuple[int, bool]:
        while True:
            pos = self._run.match(text, pos).end()
            if pos == len(text):
                return pos, final
            if text[pos] != "." or not self._has_dot:
                return pos, True
            if pos + 1 == len(text):
                return pos, final
            if not self._run.match(text, pos + 1).group():
                return pos, True
            pos += 1


@dataclass(frozen=True, slots=True)
class Hit:
    """길이까지 확정된 값."""

    length: int
    score: int
    rule: str


@dataclass(frozen=True, slots=True)
class Open:
    """접두 확정. 앞 `length`자 뒤로 어디까지 값인지는 `tail`이 정하고, 그 글자는 버린다."""

    length: int
    score: int
    rule: str
    tail: Tail


Answer = Undecided | Hit | Open


class Detector(Protocol):
    """창 하나를 보고 창의 첫 글자에서 시작하는 값이 있는지 답한다.

    `at_end`이거나 `text`가 64자면 `WAIT`를 돌려주지 않는다. 확정한 답은 뒤에
    무엇이 이어져도 같아야 한다.
    """

    @property
    def kind(self) -> Kind: ...

    @property
    def first(self) -> frozenset[str]: ...

    def match(self, w: Window, policy: Policy) -> Answer: ...


# 글자 하나짜리 정규식, 또는 갈래(각각 다시 모양) 목록의 나열
Shape = Sequence["str | Sequence[Shape]"]

DIGITS = frozenset("0123456789")
_NOT_JOINED_ON_RIGHT = r"(?![0-9A-Za-z])(?![-.][0-9])"
DIGIT_JOINERS = frozenset("-.")


# 번호의 묶음 사이. 하이픈 하나(양옆 한 칸까지)나 공백 두 칸까지 온다.
# 같은 글자를 두 가지로 읽을 수 있으면 정규식이 되짚느라 느려지므로 첫 글자로 갈래를 나눈다.
SEPARATORS: Sequence[Shape] = (["-", " ?"], [" ", "-?", " ?"])
SEPARATOR: Shape = [[*SEPARATORS, []]]
_WIDE_GAP = re.compile("[- ][- ]")


def digits(count: int) -> list[str]:
    return ["[0-9]"] * count


def grouped(*sizes: int, separator: Shape = SEPARATOR) -> Shape:
    """자릿수대로 나눠 적은 번호."""
    first, *rest = sizes
    return digits(first) + [item for size in rest for item in (*separator, *digits(size))]


def is_separated(value: str) -> bool:
    """한 번호로 나눠 적었는지. 넓게 벌어진 것은 근거로 보지 않는다."""
    return not DIGITS.issuperset(value) and not has_wide_gap(value)


def has_wide_gap(value: str) -> bool:
    """표의 칸 사이나 `날짜 - 금액`처럼 다른 값과의 사이일 수 있게 벌어졌는지."""
    return _WIDE_GAP.search(value) is not None


class NumberMatcher:
    """더 긴 번호의 일부가 아닌 번호를 찾는다. 이름표마다 모양이 하나다.

    한 자리에 길이가 다른 모양이 맞을 수 있으면 긴 모양을 앞에 둔다.
    """

    def __init__(self, shapes: Mapping[str, Shape]) -> None:
        forms = "|".join(f"(?P<{name}>{full(shape)})" for name, shape in shapes.items())
        self._full = re.compile(f"(?:{forms}){_NOT_JOINED_ON_RIGHT}")
        self._prefix = re.compile("|".join(prefix(shape) for shape in shapes.values()))
        self._longest = max(map(longest, shapes.values()))

    def match(self, w: Window) -> re.Match[str] | Undecided:
        if joined_on_left(w.left):
            return NO
        found = self._full.match(w.text)
        if not w.at_end:
            if found is not None and not _right_edge_is_known(w.text, found.end()):
                return WAIT
            # 가장 긴 번호보다 글자가 많으면 더 받아도 번호가 되지 않는다.
            if len(w.text) <= self._longest and self._prefix.fullmatch(w.text):
                return WAIT
        return NO if found is None else found


def joined_on_left(left: str) -> bool:
    """바로 왼쪽이 영문·숫자나 `숫자-`, `숫자.`이면 더 긴 번호의 일부로 본다."""
    if is_ascii_alnum(left[-1:]):
        return True
    return left[-1:] in DIGIT_JOINERS and left[-2:-1] in DIGITS


def _right_edge_is_known(text: str, end: int) -> bool:
    rest = text[end : end + 2]
    return len(rest) == 2 or (len(rest) == 1 and rest not in DIGIT_JOINERS)


def full(shape: Shape) -> str:
    """`shape`에 맞는 문자열의 정규식."""
    return "".join(
        item if isinstance(item, str) else f"(?:{'|'.join(map(full, item))})" for item in shape
    )


def longest(shape: Shape) -> int:
    """`shape`에 맞는 문자열의 최대 길이."""
    return sum(1 if isinstance(item, str) else max(map(longest, item)) for item in shape)


def prefix(shape: Shape) -> str:
    """`shape`에 맞는 문자열의 앞부분이면 `fullmatch`하는 정규식."""
    if not shape:
        return ""
    item, rest = shape[0], prefix(shape[1:])
    if isinstance(item, str):
        return f"(?:{item}{rest})?"
    branches = [*map(prefix, item), full([item]) + rest]
    return f"(?:{'|'.join(branches)})"
