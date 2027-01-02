"""휴대전화, 유선전화, 인터넷전화, 개인번호. 앞자리와 자릿수만 보고 실제 배정 여부는 보지 않는다.

`+82 (0)10`이나 `+82-010`처럼 국가 번호 뒤에 국내용 0을 남긴 표기도 받는다.
"""

from garim.chars import ESCAPED_PLUS, FILLER, UNICODE_ESCAPE_START
from garim.detectors.base import (
    SEPARATORS,
    Answer,
    Hit,
    NumberMatcher,
    Shape,
    Undecided,
    Window,
    digits,
    is_separated,
)
from garim.model import Kind, Policy

PLAIN_SCORE = 60
SEPARATED_SCORE = 80

_SEPARATOR: Shape = [[[r"\."], *SEPARATORS, []]]
# 앞에 0이 붙은 일반 번호와 헷갈리지 않게 `0082`는 뒤를 띄웠을 때만 국가 번호로 본다.
_REQUIRED_SEPARATOR: Shape = [[[r"\."], *SEPARATORS]]
_KEPT_ZERO: Shape = [[[r"\(", "0", r"\)", *_SEPARATOR], ["0?"]]]
_ESCAPED_PLUS = UNICODE_ESCAPE_START + ESCAPED_PLUS
_THREE_OR_FOUR = [*digits(3), "[0-9]?"]


def _phone(area: Shape, exchange: Shape) -> Shape:
    """`area`는 맨 앞 0을 뺀 앞자리, `exchange`는 가운데 자리다."""
    country = [
        [
            [[[r"\+"], [*_ESCAPED_PLUS]], "8", "2", *_SEPARATOR],
            ["0", "0", "8", "2", *_REQUIRED_SEPARATOR],
        ]
    ]
    domestic = ["0", *area, r"\)?"]
    parenthesized = [r"\(", "0", *area, r"\)"]
    international = [*country, *_KEPT_ZERO, *area]
    lead: Shape = [[domestic, parenthesized, international]]
    return [*lead, *_SEPARATOR, *exchange, *_SEPARATOR, *digits(4)]


_MATCHER = NumberMatcher(
    {
        "mobile": [[_phone(["1", "0"], digits(4)), _phone(["1", "[16-9]"], _THREE_OR_FOUR)]],
        "landline": _phone(
            [[["2"], ["3", "[1-3]"], ["4", "[1-4]"], ["5", "[1-5]"], ["6", "[1-4]"]]],
            _THREE_OR_FOUR,
        ),
        "internet": _phone(["7", "0"], digits(4)),
        "personal": _phone(["5", "0", "[0-9]"], _THREE_OR_FOUR),
    }
)


class PhoneDetector:
    kind = Kind.PHONE
    first = frozenset("0(+" + FILLER)

    def match(self, w: Window, policy: Policy) -> Answer:
        found = _MATCHER.match(w)
        if isinstance(found, Undecided):
            return found
        value = found.group()
        number = value.removeprefix(_ESCAPED_PLUS).removeprefix("+")
        score = SEPARATED_SCORE if is_separated(number) else PLAIN_SCORE
        return Hit(len(value), score, f"phone.{found.lastgroup}")
