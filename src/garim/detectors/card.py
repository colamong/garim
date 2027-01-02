"""카드번호. Luhn 검증을 통과했거나, 카드라고 적혔고 카드 묶음대로 나뉜 번호를 가린다.

앞자리와 자릿수는 en.wikipedia.org/wiki/Payment_card_number 와 공개 BIN 자료를 대조했다.
9로 시작하는 국내 전용 카드가 모두 Luhn을 따르는지는 공식 자료로 확인하지 못했다.
"""

import re

from garim.detectors.base import (
    NO,
    SEPARATOR,
    WAIT,
    Answer,
    Hit,
    NumberMatcher,
    Shape,
    Window,
    digits,
    has_wide_gap,
    is_separated,
)
from garim.detectors.context import (
    FollowingWords,
    any_word,
    last_other_number_name,
    last_word,
)
from garim.model import Kind, Policy

MISTYPED_SCORE = 60
PLAIN_SCORE = 60
SUPPORTED_SCORE = 80


def _card(prefix: Shape, prefix_length: int, *groups: int) -> NumberMatcher:
    """앞자리로 시작하고 `groups`대로 묶인 번호. 첫 묶음은 앞자리를 포함한다."""
    first, *rest = groups
    shape = [*prefix, *digits(first - prefix_length)]
    for size in rest:
        shape += [*SEPARATOR, *digits(size)]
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

# 첫 글자마다 짧은 번호부터 둔다. 붙여 쓴 번호는 짧은 쪽이 맞으면 뒤의 숫자를 끌어들이지 않는다.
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


# `카드`가 들었지만 결제 카드가 아닌 말
_NOT_CARD_BEFORE = ("메모리", "그래픽", "포스트")
_NOT_CARD_AFTER = ("뉴스", "게임", "놀이", "섹션", "지갑", "리더")
_NAME_BEFORE = re.compile(
    rf"(?:{'|'.join(_NOT_CARD_BEFORE)}) ?카드|카드 ?(?:{'|'.join(_NOT_CARD_AFTER)})"
    r"|(?P<word>카드|(?<![a-z])(?:credit|debit|check|bank)?card(?:s|no|num|number)?(?![a-z]))"
)
_NAME_AFTER = FollowingWords(
    any_word(*(kind + "카드" for kind in ("", "신용", "체크", "법인"))),
    exceptions=[*"카드", " ?", *any_word(*_NOT_CARD_AFTER)],
)


class CardDetector:
    kind = Kind.CARD
    first = frozenset(_MATCHERS)

    def match(self, w: Window, policy: Policy) -> Answer:
        shortest = valid_length = grouped_length = 0
        for matcher in _MATCHERS.get(w.text[0], ()):
            found = matcher.match(w)
            if found is WAIT:
                return WAIT
            if isinstance(found, re.Match):
                value = found.group()
                shortest = shortest or len(value)
                # 좁게 쓴 번호 뒤에 넓게 떨어진 숫자는 다른 값이다.
                if has_wide_gap(value[shortest:]) and not has_wide_gap(value[:shortest]):
                    continue
                if _passes_luhn(value.replace("-", "").replace(" ", "")):
                    valid_length = valid_length or len(value)
                # 카드 묶음이 더 이어지면 마지막 묶음이 남지 않게 함께 가린다.
                if _is_grouped(value):
                    grouped_length = len(value)
        length = max(valid_length, grouped_length)
        if not valid_length:
            return _match_mistyped(w, length) if length else NO
        is_supported = is_separated(w.text[:length]) or _name_before(w.left) >= 0
        return Hit(length, SUPPORTED_SCORE if is_supported else PLAIN_SCORE, "card")


def _match_mistyped(w: Window, length: int) -> Answer:
    """잘못 적은 카드번호도 개인정보다. 다른 번호일 수 있어 카드라고 적혔을 때만 가린다."""
    name, other_name = _name_before(w.left), last_other_number_name(w.left)
    if other_name > name:
        return NO
    if name < 0:
        named = _NAME_AFTER.match(w.text[length:], w.at_end)
        if named is WAIT:
            return WAIT
        if not named:
            return NO
    return Hit(length, MISTYPED_SCORE, "card")


def _name_before(left: str) -> int:
    return last_word(left.lower(), _NAME_BEFORE)


def _is_grouped(value: str) -> bool:
    return max(map(len, re.split("[- ]+", value))) <= _LONGEST_GROUP


def _passes_luhn(number: str) -> bool:
    doubled = "".join(str(int(digit) * 2) for digit in number[-2::-2])
    return sum(map(int, number[-1::-2] + doubled)) % 10 == 0
