"""주민등록번호와 외국인등록번호. 점수표는 설계 6.1절."""

from datetime import date

from garim.detectors.base import (
    DIGITS,
    NO,
    SEPARATOR,
    Answer,
    Hit,
    NumberMatcher,
    Undecided,
    Window,
    digits,
    has_wide_gap,
    is_separated,
)
from garim.model import MAX_SCORE, Kind, Policy

CONTEXT_WORDS = (
    *("주민등록번호", "주민번호", "외국인등록번호", "외국인번호", "생년월일"),
    *("주민등록 번호", "주민 번호", "외국인등록 번호", "외국인 번호"),
)

VALID_DATE = 40
SEPARATOR_BONUS = 20
CONTEXT_BONUS = 30
CHECKSUM_BONUS = 20
OLD_BIRTH_PENALTY = 10

_BIRTH_LENGTH = 6
_SERIAL_LENGTH = 7
_CHECKSUM_WEIGHTS = (2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5)
# 외국인등록번호는 체크 숫자에 2를 더한다. 공식 문서는 찾지 못했고 공개 구현 세 곳이 같다.
# saybox.co.kr/534, happyjung.com/lecture/756, rabbit1.infopot.kr(외국인 등록번호 체크 로직)
_FOREIGNER_CHECK_OFFSET = 2

_MATCHER = NumberMatcher(
    {
        "rrn": [
            *digits(2),
            [["0", "[1-9]"], ["1", "[0-2]"]],
            [["0", "[1-9]"], ["[12]", "[0-9]"], ["3", "[01]"]],
            *SEPARATOR,
            "[1-8]",
            *digits(6),
        ]
    }
)


class RrnDetector:
    kind = Kind.RRN
    first = DIGITS

    def match(self, w: Window, policy: Policy) -> Answer:
        found = _MATCHER.match(w)
        if isinstance(found, Undecided):
            return found
        value = found.group()
        number = value[:_BIRTH_LENGTH] + value[-_SERIAL_LENGTH:]
        birth = _birth_date(number)
        if birth is None:
            return NO

        is_named = any(word in w.left for word in CONTEXT_WORDS)
        if has_wide_gap(value) and not is_named:
            return NO
        score = VALID_DATE
        if is_separated(value):
            score += SEPARATOR_BONUS
        if is_named:
            score += CONTEXT_BONUS
        if _checksum_matches(number):
            score += CHECKSUM_BONUS
        elif birth < policy.rrn_reform_date:
            score -= OLD_BIRTH_PENALTY
        return Hit(len(value), min(score, MAX_SCORE), "rrn")


def birth_year(value: str) -> int:
    """성별 자리 1·2·5·6은 1900년대, 3·4·7·8은 2000년대다."""
    century = 1900 if value[-_SERIAL_LENGTH] in "1256" else 2000
    return century + int(value[:2])


def _birth_date(number: str) -> date | None:
    try:
        return date(birth_year(number), int(number[2:4]), int(number[4:6]))
    except ValueError:  # 2월 30일처럼 달력에 없는 날
        return None


def _checksum_matches(number: str) -> bool:
    total = sum(
        int(digit) * weight for digit, weight in zip(number[:-1], _CHECKSUM_WEIGHTS, strict=True)
    )
    offset = _FOREIGNER_CHECK_OFFSET if number[_BIRTH_LENGTH] in "5678" else 0
    return (11 - total % 11 + offset) % 10 == int(number[-1])
