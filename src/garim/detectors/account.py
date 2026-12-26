"""계좌번호. 형식만으로는 다른 번호와 구별할 수 없어 왼쪽에 관련 단어가 있을 때만 가린다.

10~14자리는 나무위키 「계좌번호」와 은행별 형식을 정리한 글에서 확인했다. 은행 공식 문서는
찾지 못했다. 은행마다 묶음이 달라 `-`의 위치는 보지 않는다.
"""

from garim.detectors.base import (
    DIGITS,
    LEFT_CONTEXT,
    NO,
    Answer,
    Hit,
    NumberMatcher,
    Undecided,
    Window,
    joined_on_left,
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
# 번호 바로 앞에 있으면 계좌가 아닌 다른 번호의 이름표다.
OTHER_NUMBER_NAMES = ("고객번호", "거래번호", "승인번호", "주문번호", "송장번호")
OTHER_NAME_REACH = 10

PLAIN_SCORE = 60
SEPARATED_SCORE = 70

_NEXT_DIGIT = ["-?", "[0-9]"]
_OPTIONAL_DIGIT = [[_NEXT_DIGIT, []]]
_MATCHER = NumberMatcher({"account": ["[0-9]", *_NEXT_DIGIT * 9, *_OPTIONAL_DIGIT * 4]})


class AccountDetector:
    kind = Kind.ACCOUNT
    first = DIGITS

    def match(self, w: Window, policy: Policy) -> Answer:
        # 왼쪽만 보고 정해지는 조건을 먼저 본다. 단어가 없으면 번호를 붙잡지 않는다.
        if joined_on_left(w.left) or not _has_context(w):
            return NO
        found = _MATCHER.match(w)
        if isinstance(found, Undecided):
            return found
        value = found.group()
        score = SEPARATED_SCORE if "-" in value else PLAIN_SCORE
        return Hit(len(value), score, "account")


def _has_context(w: Window) -> bool:
    """번호에 가장 가까운 단서가 계좌인지 본다.

    `이체 거래번호`처럼 계좌 단어 뒤에 다른 번호의 이름이 오면 그 이름이 번호를 가리킨다.
    """
    other_name = _last_position(w.left, OTHER_NUMBER_NAMES)
    if other_name >= 0 and any(name in w.left[-OTHER_NAME_REACH:] for name in OTHER_NUMBER_NAMES):
        return False
    evidence = _last_position(w.left, CONTEXT_WORDS)
    if w.prev_kind is Kind.ACCOUNT and w.prev_gap <= LEFT_CONTEXT:
        evidence = max(evidence, len(w.left) - w.prev_gap)
    return evidence > other_name


def _last_position(text: str, words: tuple[str, ...]) -> int:
    return max(text.rfind(word) for word in words)
