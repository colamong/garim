"""가린 자리에 넣을 문구."""

from garim.detectors.private_ip import network_block
from garim.detectors.rrn import birth_year
from garim.model import Action, Kind

_LABELS = {
    Kind.SECRET: "[비밀값]",
    Kind.EMAIL: "[이메일]",
    Kind.RRN: "[주민번호]",
    Kind.CARD: "[카드번호]",
    Kind.PHONE: "[전화번호]",
    Kind.DRIVER_LICENSE: "[면허번호]",
    Kind.PASSPORT: "[여권번호]",
    Kind.ACCOUNT: "[계좌번호]",
    Kind.PRIVATE_IP: "[사설IP]",
}

_PHONE_TYPES = {
    "phone.mobile": "[휴대전화]",
    "phone.landline": "[유선전화]",
    "phone.internet": "[인터넷전화]",
    "phone.personal": "[개인번호]",
}


def render(kind: Kind, action: Action, rule: str, value: str) -> str:
    """`value`는 글자 바꾸기가 끝난 값이다. 접두 확정이면 지금까지 본 앞부분이다."""
    if action is Action.GENERALIZE:
        if kind is Kind.RRN:
            return f"[주민번호:{birth_year(value) // 10 * 10}년대생]"
        if kind is Kind.PHONE:
            return _PHONE_TYPES[rule]
        if kind is Kind.PRIVATE_IP:
            return f"[사설IP:{network_block(value)}]"
    return _LABELS[kind]
