"""번호 앞뒤의 낱말로 무슨 번호인지 판정한다."""

import re

from garim.detectors.base import WAIT, Shape, Undecided, full, prefix

# 번호 앞에 있으면 계좌나 카드가 아닌 다른 번호의 이름표다.
_OTHER_NUMBER_NAME = re.compile("(?:고객|거래|승인|주문|송장) ?번호")

# `번호 (이름)`, `번호번 이름`, `번호는 이름`처럼 바로 이어지는 말만 본다.
_LINK: Shape = ["번?", "[은는이가을를도의]?", " ?", r"\(?"]

_NOTHING: Shape = ["(?!)"]


def any_word(*words: str) -> Shape:
    return [[[*word] for word in words]]


def last_position(text: str, words: tuple[str, ...]) -> int:
    return max(text.rfind(word) for word in words)


def last_word(text: str, pattern: re.Pattern[str]) -> int:
    """`pattern`의 `word` 묶음에 마지막으로 맞은 자리. 없으면 -1이다."""
    return max((found.start("word") for found in pattern.finditer(text)), default=-1)


def last_other_number_name(left: str) -> int:
    return max((found.start() for found in _OTHER_NUMBER_NAME.finditer(left)), default=-1)


class FollowingWords:
    """번호 바로 뒤에 오는 이름을 찾는다. 이름일 수 있는 동안만 기다린다.

    `exceptions`는 이름으로 시작하지만 뜻이 다른 말이다. `계좌`는 이름이고 `계좌이체`는 아니다.
    """

    def __init__(self, words: Shape, *other_forms: Shape, exceptions: Shape = _NOTHING) -> None:
        names: Shape = [[[*_LINK, *words], *other_forms]]
        others: Shape = [*_LINK, *exceptions]
        self._name, self._name_prefix = re.compile(full(names)), re.compile(prefix(names))
        self._other, self._other_prefix = re.compile(full(others)), re.compile(prefix(others))

    def match(self, rest: str, at_end: bool) -> bool | Undecided:
        if self._other.match(rest):
            return False
        if not at_end and self._other_prefix.fullmatch(rest):
            return WAIT
        if self._name.match(rest):
            return True
        return WAIT if not at_end and self._name_prefix.fullmatch(rest) else False
