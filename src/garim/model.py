"""공개 타입: 항목, 정책, 결과, 예외."""

from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from types import MappingProxyType
from typing import NamedTuple, TypeVar

DEFAULT_THRESHOLD = 50
MAX_SCORE = 100
RRN_REFORM_DATE = date(2020, 10, 5)

_E = TypeVar("_E", bound=StrEnum)


class Kind(StrEnum):
    """검출 항목. 선언 순서가 같은 위치에서 겹칠 때의 우선순위다."""

    SECRET = "secret"
    EMAIL = "email"
    RRN = "rrn"
    CARD = "card"
    PHONE = "phone"
    DRIVER_LICENSE = "driver_license"
    PASSPORT = "passport"
    ACCOUNT = "account"
    PRIVATE_IP = "private_ip"


class Action(StrEnum):
    LABEL = "label"
    GENERALIZE = "generalize"


GENERALIZABLE = frozenset({Kind.RRN, Kind.PHONE, Kind.PRIVATE_IP})


class PolicyError(ValueError):
    """정책 설정이 잘못됐다."""


class StreamClosed(RuntimeError):
    """끝났거나 버렸거나 오류가 난 스트림을 다시 썼다."""


@dataclass(frozen=True, slots=True)
class Finding:
    """검출 결과 하나. 위치는 원문 기준이고 원문 값은 담지 않는다."""

    kind: Kind
    start: int
    end: int
    score: int
    rule: str


class Masked(NamedTuple):
    text: str
    findings: tuple[Finding, ...]


@dataclass(frozen=True)
class Policy:
    """무엇을 어떻게 가릴지 정한다. 만든 뒤에는 바꿀 수 없다."""

    kinds: frozenset[Kind] = frozenset(Kind)
    thresholds: Mapping[Kind, int] = field(default_factory=dict)
    actions: Mapping[Kind, Action] = field(default_factory=dict)
    rrn_reform_date: date = RRN_REFORM_DATE

    def __post_init__(self) -> None:
        kinds = frozenset(_member(Kind, kind) for kind in self.kinds)
        thresholds = dict.fromkeys(Kind, DEFAULT_THRESHOLD)
        for kind, threshold in self.thresholds.items():
            thresholds[_member(Kind, kind)] = _checked_threshold(threshold)
        actions = dict.fromkeys(Kind, Action.LABEL)
        for name, action in self.actions.items():
            kind = _member(Kind, name)
            actions[kind] = _member(Action, action)
            if actions[kind] is Action.GENERALIZE and kind not in GENERALIZABLE:
                raise PolicyError(f"{kind.name} does not support GENERALIZE")
        reform_date = self.rrn_reform_date
        if not isinstance(reform_date, date) or isinstance(reform_date, datetime):
            raise PolicyError("rrn_reform_date must be a datetime.date")

        object.__setattr__(self, "kinds", kinds)
        object.__setattr__(self, "thresholds", MappingProxyType(thresholds))
        object.__setattr__(self, "actions", MappingProxyType(actions))


def _member(enum: type[_E], value: object) -> _E:
    """잘못 넘긴 값이 원문일 수 있어 예외에는 쓸 수 있는 이름만 적는다."""
    with suppress(ValueError):
        return enum(value)
    raise PolicyError(f"unknown {enum.__name__}, expected one of: {', '.join(enum)}")


def _checked_threshold(value: object) -> int:
    if type(value) is not int or not 0 <= value <= MAX_SCORE:
        raise PolicyError(f"threshold must be an integer from 0 to {MAX_SCORE}")
    return value
