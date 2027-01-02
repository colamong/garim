"""계좌번호. 옆에 관련 단어가 있거나 은행이 쓰는 묶음으로 나뉜 번호를 가린다.

10~14자리는 나무위키 「계좌번호」와 은행별 형식을 정리한 글에서 확인했다. 은행 공식 문서는
찾지 못했다. 은행마다 묶음이 달라 단어가 있으면 `-`의 위치는 보지 않는다. 띄어 쓴 숫자는 금액이나
날짜일 수 있어, 단어가 앞에 있고 은행의 묶음과 맞을 때만 계좌로 본다.
"""

import re

from garim.detectors.base import (
    DIGITS,
    LEFT_CONTEXT,
    NO,
    SEPARATORS,
    WAIT,
    Answer,
    Hit,
    NumberMatcher,
    Shape,
    Undecided,
    Window,
    grouped,
    has_wide_gap,
    is_separated,
)
from garim.detectors.context import (
    FollowingWords,
    any_word,
    last_other_number_name,
    last_position,
)
from garim.model import Kind, Policy

# 우리·하나·국민·기업은 일상어이고 부산 등은 지명이라 `은행`이 붙을 때만 인정한다.
CONTEXT_WORDS = (
    *("계좌", "통장", "입금", "송금", "이체"),
    *("국민은행", "우리은행", "하나은행", "기업은행", "신한", "농협"),
    *("카카오뱅크", "토스뱅크", "케이뱅크", "새마을", "신협", "우체국", "수협"),
    *("부산은행", "대구은행", "광주은행", "전북은행", "경남은행", "제주은행"),
    *("SC제일", "씨티"),
)
OTHER_NAME_REACH = 10

GROUPED_SCORE = 50
PLAIN_SCORE = 60
SEPARATED_SCORE = 70

_NEXT_DIGIT = ["-?", "[0-9]"]
_OPTIONAL_DIGIT = [[_NEXT_DIGIT, []]]
# 은행이 쓰는 묶음 중 송장(4-4-4)·등기(5-4-4)·사업자번호(3-2-5)와 겹치지 않는 것
_BANK_GROUPS = (
    *((3, 2, 6), (3, 3, 6), (4, 3, 6), (6, 2, 6)),
    *((4, 2, 7), (3, 6, 5), (3, 4, 4, 2)),
)
_BANK_GROUPED = re.compile(
    "|".join("-".join(f"[0-9]{{{size}}}" for size in sizes) for sizes in _BANK_GROUPS)
)
_PLAIN: Shape = ["[0-9]", *_NEXT_DIGIT * 9, *_OPTIONAL_DIGIT * 4]
_SPACED: Shape = [[grouped(*sizes, separator=[[*SEPARATORS]]) for sizes in _BANK_GROUPS]]
_MATCHER = NumberMatcher({"account": _PLAIN})
_NAMED_MATCHER = NumberMatcher({"spaced": _SPACED, "account": _PLAIN})

# `2026 01 1500000`이나 `202601 12 150000`처럼 띄어 쓴 날짜와 금액은 은행의 묶음과 모양이 같다.
_YEAR_MONTH = re.compile("(?:19|20)[0-9]{2}[- ]*(?:0[1-9]|1[0-2])[- ]")

# 묶음만으로 가릴 때는 번호 가까이에 이런 말이 있으면 다른 번호로 본다.
_ANY_NUMBER_NAME = re.compile("번호|코드|접수|예약|문의|주문|배송|택배|물류|송장|등기|반품")

_MOVING_MONEY = ("입금", "송금", "이체")
_NAME_AFTER = FollowingWords(
    any_word(*(word for word in CONTEXT_WORDS if word not in _MOVING_MONEY)),
    ["번?", "으?", "로", " ?", *any_word(*_MOVING_MONEY)],
    # `번호 계좌이체 완료`의 번호는 계좌가 아니라 거래번호일 때가 많다.
    exceptions=[*"계좌", " ?", *"이체"],
)


class AccountDetector:
    kind = Kind.ACCOUNT
    first = DIGITS

    def match(self, w: Window, policy: Policy) -> Answer:
        found = _NAMED_MATCHER.match(w)
        if found is NO:
            return NO
        evidence = _evidence(w)
        plain = _MATCHER.match(w)
        if evidence < 0 or _has_other_value(found, plain):
            found = plain
        if found is NO:
            return NO
        # 다른 번호의 이름표가 붙은 번호는 붙잡지 않는다.
        other_name = last_other_number_name(w.left)
        close = len(w.left) - OTHER_NAME_REACH
        if other_name >= 0 and other_name >= min(evidence, close):
            return NO
        if isinstance(found, Undecided):
            return found
        value = found.group()
        if evidence < 0:
            named = _NAME_AFTER.match(w.text[len(value) :], w.at_end)
            if named is WAIT:
                return WAIT
            if not named:
                near = w.left[-OTHER_NAME_REACH:]
                is_bank_number = _BANK_GROUPED.fullmatch(value) and not _ANY_NUMBER_NAME.search(
                    near
                )
                return Hit(len(value), GROUPED_SCORE, "account") if is_bank_number else NO
        score = SEPARATED_SCORE if is_separated(value) else PLAIN_SCORE
        return Hit(len(value), score, "account")


def _has_other_value(found: re.Match[str] | Undecided, plain: re.Match[str] | Undecided) -> bool:
    """띄어 쓴 번호가 날짜와 금액이거나, 끝난 번호에 넓게 떨어진 숫자를 이은 것인지."""
    if isinstance(found, Undecided):
        return False
    value = found.group()
    end = len(value) if isinstance(plain, Undecided) else plain.end()
    return _YEAR_MONTH.match(value) is not None or has_wide_gap(value[end:])


def _evidence(w: Window) -> int:
    """번호에 가장 가까운 계좌 단서의 위치. 없으면 -1이다."""
    evidence = last_position(w.left, CONTEXT_WORDS)
    if w.prev_kind is Kind.ACCOUNT and w.prev_gap <= LEFT_CONTEXT:
        evidence = max(evidence, len(w.left) - w.prev_gap)
    return evidence
