"""운전면허번호. 지역 번호 2자리, 발급 연도 2자리, 일련번호 6자리, 확인 번호 2자리.

지역 번호 11~28은 나무위키 「운전면허」와 ko-pii·Presidio의 공개 규칙을 대조했다. 경찰청
공식 문서는 찾지 못했다. 확인 번호의 계산식은 공개되지 않아 형식만 본다.
"""

import re

from garim.detectors.base import (
    SEPARATOR,
    Answer,
    Hit,
    NumberMatcher,
    Undecided,
    Window,
    grouped,
    is_separated,
)
from garim.detectors.context import last_position
from garim.model import Kind, Policy

CONTEXT_WORDS = ("면허",)

PLAIN_SCORE = 40
SEPARATED_SCORE = 60
NAMED_SCORE = 80

_GROUP_COUNT = 4
_MATCHER = NumberMatcher(
    {
        "driver_license": [
            [["1", "[1-9]"], ["2", "[0-8]"]],
            *SEPARATOR,
            *grouped(2, 6, 2),
        ]
    }
)


class DriverLicenseDetector:
    kind = Kind.DRIVER_LICENSE
    first = frozenset("12")

    def match(self, w: Window, policy: Policy) -> Answer:
        found = _MATCHER.match(w)
        if isinstance(found, Undecided):
            return found
        value = found.group()
        if last_position(w.left, CONTEXT_WORDS) >= 0:
            score = NAMED_SCORE
        else:
            fully = is_separated(value) and len(re.split("[- ]+", value)) == _GROUP_COUNT
            score = SEPARATED_SCORE if fully else PLAIN_SCORE
        return Hit(len(value), score, "driver_license")
