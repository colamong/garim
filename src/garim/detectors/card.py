"""카드번호. Luhn 검증을 통과했거나, 카드라고 적혔고 카드 묶음대로 나뉜 번호를 가린다.

앞자리와 자릿수는 en.wikipedia.org/wiki/Payment_card_number 와 공개 BIN 자료를 대조했다.
9로 시작하는 국내 전용 카드가 모두 Luhn을 따르는지는 공식 자료로 확인하지 못했다.
"""

import re

from garim.detectors.base import NO, WAIT, Answer, Hit, NumberMatcher, Shape, Window, digits
from garim.detectors.context import (
    FollowingWords,
    any_word,
    last_other_number_name,
    last_position,
)
from garim.model import Kind, Policy

CONTEXT_WORDS = ("카드", "card")

MISTYPED_SCORE = 60
PLAIN_SCORE = 60
SUPPORTED_SCORE = 80

_SEPARATOR = "[- ]?"


def _card(prefix: Shape, prefix_length: int, *groups: int) -> NumberMatcher:
    """앞자리로 시작하고 `groups`대로 묶인 번호. 첫 묶음은 앞자리를 포함한다."""
    first, *rest = groups
    shape = [*prefix, *digits(first - prefix_length)]
    for size in rest:
        shape += [_SEPARATOR, *digits(size)]
    return NumberMatcher({"card": shape})


_FOUR_GROUPS = (4, 4, 4, 4)
_LONGEST_GROUP = 6
_MASTERCARD_2_SERIES = [
    [
        ["2", "2", "2", "[1-9]"],
        ["2", "2", "[3-9]", "[0-9]"],
        ["2", "[3-6]", "[0-9]", "[0-9]"],
        ["2", "7", "[01]", "[0-9]"],
        ["2", "7", "2", "0"],
    ]
]

# 첫 글자마다 짧은 번호부터 본다. 짧은 번호가 맞으면 뒤의 숫자를 더 끌어들이지 않는다.
_MATCHERS: dict[str, tuple[NumberMatcher, ...]] = {
    "2": (_card(_MASTERCARD_2_SERIES, 4, *_FOUR_GROUPS),),
    "3": (
        _card(["3", [["0", "[0-5]"], ["[68]", "[0-9]"]]], 3, 4, 6, 4),
        _card(["3", "[47]"], 2, 4, 6, 5),
        _card(["3", "5", [["2", "[89]"], ["[3-8]", "[0-9]"]]], 4, *_FOUR_GROUPS),
    ),
    "4": (_card(["4"], 1, *_FOUR_GROUPS), _card(["4"], 1, *_FOUR_GROUPS, 3)),
    "5": (_card(["5", "[1-5]"], 2, *_FOUR_GROUPS),),
    "6": (
        _card(["6", "2"], 2, *_FOUR_GROUPS),
        *(_card(["6", "2"], 2, *_FOUR_GROUPS, extra) for extra in (1, 2, 3)),
    ),
    "9": (_card(["9"], 1, *_FOUR_GROUPS),),
}


_NAME_AFTER = FollowingWords(any_word(*(kind + "카드" for kind in ("", "신용", "체크", "법인"))))


class CardDetector:
    kind = Kind.CARD
    first = frozenset(_MATCHERS)

    def match(self, w: Window, policy: Policy) -> Answer:
        mistyped = None  # 카드 묶음대로 나뉘었지만 Luhn이 틀린 번호
        for matcher in _MATCHERS.get(w.text[0], ()):
            found = matcher.match(w)
            if found is WAIT:
                return WAIT
            if isinstance(found, re.Match):
                value = found.group()
                number = value.replace("-", "").replace(" ", "")
                if _passes_luhn(number):
                    supported = len(number) < len(value) or _word_before(w.left) >= 0
                    score = SUPPORTED_SCORE if supported else PLAIN_SCORE
                    return Hit(len(value), score, "card")
                if mistyped is None and _is_grouped(value):
                    mistyped = value
        return NO if mistyped is None else _match_mistyped(w, len(mistyped))


def _match_mistyped(w: Window, length: int) -> Answer:
    """잘못 적은 카드번호도 개인정보다. 다른 번호일 수 있어 카드라고 적혔을 때만 가린다."""
    word, other_name = _word_before(w.left), last_other_number_name(w.left)
    if other_name > word:
        return NO
    if word < 0:
        name = _NAME_AFTER.match(w.text[length:], w.at_end)
        if name is WAIT:
            return WAIT
        if name is None:
            return NO
    return Hit(length, MISTYPED_SCORE, "card")


def _word_before(left: str) -> int:
    return last_position(left.lower(), CONTEXT_WORDS)


def _is_grouped(value: str) -> bool:
    return max(map(len, re.split("[- ]", value))) <= _LONGEST_GROUP


def _passes_luhn(number: str) -> bool:
    doubled = "".join(str(int(digit) * 2) for digit in number[-2::-2])
    return sum(map(int, number[-1::-2] + doubled)) % 10 == 0
