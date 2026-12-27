"""여권번호. 제품 번호와 모양이 같은 형식은 옆에 `여권`이 있을 때만 가린다.

한국 여권은 영문 1자와 숫자 8자리였고, 2021년 12월부터 `M123A4567`처럼 다섯째 자리도 영문이다.
이 형식은 다른 번호와 겹치는 일이 드물어 단어가 없어도 가린다.
영문 2자와 숫자 7자리는 예전 한국 여권과 일본 여권의 모양이다.
"""

import re
import string

from garim.detectors.base import WAIT, Answer, Hit, NumberMatcher, Undecided, Window, digits
from garim.detectors.context import FollowingWords, last_position
from garim.model import Kind, Policy

CONTEXT_WORDS = ("여권", "passport")

PLAIN_SCORE = 40
CURRENT_KOREAN_SCORE = 60
NAMED_SCORE = 80

_LETTER = "[A-Z]"
_MATCHER = NumberMatcher(
    {
        "passport": [
            _LETTER,
            [digits(8), [*digits(3), _LETTER, *digits(4)], [_LETTER, *digits(7)]],
        ]
    }
)
# 복수, 단수, 거주, 관용, 외교관 여권
_CURRENT_KOREAN = re.compile("[MSRGD][0-9]{3}[A-Z][0-9]{4}")
_ENGLISH_NAME = [f"[{letter}{letter.upper()}]" for letter in "passport"]
_NAME_AFTER = FollowingWords([[[*"여권"], _ENGLISH_NAME]])


class PassportDetector:
    kind = Kind.PASSPORT
    first = frozenset(string.ascii_uppercase)

    def match(self, w: Window, policy: Policy) -> Answer:
        found = _MATCHER.match(w)
        if isinstance(found, Undecided):
            return found
        length = found.end()
        if last_position(w.left.lower(), CONTEXT_WORDS) >= 0:
            return Hit(length, NAMED_SCORE, "passport")
        named = _NAME_AFTER.match(w.text[length:], w.at_end)
        if named is WAIT:
            return WAIT
        if named:
            return Hit(length, NAMED_SCORE, "passport")
        current = _CURRENT_KOREAN.fullmatch(found.group())
        return Hit(length, CURRENT_KOREAN_SCORE if current else PLAIN_SCORE, "passport")
