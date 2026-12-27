"""계좌번호. 옆에 관련 단어가 있거나 은행이 쓰는 묶음으로 나뉜 번호를 가린다.

10~14자리는 나무위키 「계좌번호」와 은행별 형식을 정리한 글에서 확인했다. 은행 공식 문서는
찾지 못했다. 은행마다 묶음이 달라 단어가 있으면 `-`의 위치는 보지 않는다.
"""

import re

from garim.detectors.base import (
    DIGITS,
    LEFT_CONTEXT,
    NO,
    WAIT,
    Answer,
    Hit,
    NumberMatcher,
    Undecided,
    Window,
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
_MATCHER = NumberMatcher({"account": ["[0-9]", *_NEXT_DIGIT * 9, *_OPTIONAL_DIGIT * 4]})

# 은행이 쓰는 묶음 중 송장(4-4-4)·등기(5-4-4)·사업자번호(3-2-5)와 겹치지 않는 것
_BANK_GROUPS = (
    *((3, 2, 6), (3, 3, 6), (4, 3, 6), (6, 2, 6)),
    *((4, 2, 7), (3, 6, 5), (3, 4, 4, 2)),
)
_BANK_GROUPED = re.compile(
    "|".join("-".join(f"[0-9]{{{size}}}" for size in sizes) for sizes in _BANK_GROUPS)
)

_MOVING_MONEY = ("입금", "송금", "이체")
_NAME_AFTER = FollowingWords(
    any_word(*(word for word in CONTEXT_WORDS if word not in _MOVING_MONEY)),
    ["번?", "으?", "로", " ?", *any_word(*_MOVING_MONEY)],
)
# `번호 계좌이체 완료`의 번호는 계좌가 아니라 거래번호일 때가 많다.
_ACCOUNT_WORD, _TRANSFER = "계좌", "이체"


class AccountDetector:
    kind = Kind.ACCOUNT
    first = DIGITS

    def match(self, w: Window, policy: Policy) -> Answer:
        found = _MATCHER.match(w)
        if found is NO:
            return NO
        # 다른 번호의 이름표가 붙은 번호는 붙잡지 않는다.
        evidence, other_name = _evidence(w), last_other_number_name(w.left)
        close = len(w.left) - OTHER_NAME_REACH
        if other_name > evidence or (other_name >= 0 and other_name >= close):
            return NO
        if isinstance(found, Undecided):
            return found
        value = found.group()
        if evidence < 0:
            named = _named_after(w.text[len(value) :], w.at_end)
            if named is WAIT:
                return WAIT
            if not named:
                return (
                    Hit(len(value), GROUPED_SCORE, "account")
                    if _BANK_GROUPED.fullmatch(value)
                    else NO
                )
        score = SEPARATED_SCORE if "-" in value else PLAIN_SCORE
        return Hit(len(value), score, "account")


def _evidence(w: Window) -> int:
    """번호에 가장 가까운 계좌 단서의 위치. 없으면 -1이다."""
    evidence = last_position(w.left, CONTEXT_WORDS)
    if w.prev_kind is Kind.ACCOUNT and w.prev_gap <= LEFT_CONTEXT:
        evidence = max(evidence, len(w.left) - w.prev_gap)
    return evidence


def _named_after(rest: str, at_end: bool) -> bool | Undecided:
    found = _NAME_AFTER.match(rest, at_end)
    if not isinstance(found, re.Match):
        return WAIT if found is WAIT else False
    if not found.group().endswith(_ACCOUNT_WORD):
        return True
    after = rest[found.end() : found.end() + len(_TRANSFER)]
    if not at_end and after != _TRANSFER and _TRANSFER.startswith(after):
        return WAIT
    return after != _TRANSFER
