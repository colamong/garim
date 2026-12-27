"""번호 앞뒤의 낱말로 무슨 번호인지 판정한다."""

import re

from garim.detectors.base import WAIT, Shape, Undecided, full, prefix

# 번호 앞에 있으면 계좌나 카드가 아닌 다른 번호의 이름표다.
_OTHER_NUMBER_NAME = re.compile("(?:고객|거래|승인|주문|송장) ?번호")

# `번호 (이름)`, `번호번 이름`, `번호는 이름`처럼 바로 이어지는 말만 본다.
_LINK: Shape = ["번?", "[은는이가을를도의]?", " ?", r"\(?"]


def any_word(*words: str) -> Shape:
    return [[[*word] for word in words]]


def last_position(text: str, words: tuple[str, ...]) -> int:
    return max(text.rfind(word) for word in words)


def last_other_number_name(left: str) -> int:
    return max((found.start() for found in _OTHER_NUMBER_NAME.finditer(left)), default=-1)


class FollowingWords:
    """번호 바로 뒤에 오는 이름을 찾는다. 이름일 수 있는 동안만 기다린다."""

    def __init__(self, words: Shape, *other_forms: Shape) -> None:
        shape: Shape = [[[*_LINK, *words], *other_forms]]
        self._full = re.compile(full(shape))
        self._prefix = re.compile(prefix(shape))

    def match(self, rest: str, at_end: bool) -> re.Match[str] | Undecided | None:
        found = self._full.match(rest)
        if found is None and not at_end and self._prefix.fullmatch(rest):
            return WAIT
        return found
