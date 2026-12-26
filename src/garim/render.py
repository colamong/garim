"""가린 자리에 넣을 문구."""

from garim.model import Kind

_LABELS = {
    Kind.SECRET: "[비밀값]",
    Kind.EMAIL: "[이메일]",
    Kind.RRN: "[주민번호]",
    Kind.CARD: "[카드번호]",
    Kind.PHONE: "[전화번호]",
    Kind.ACCOUNT: "[계좌번호]",
    Kind.PRIVATE_IP: "[사설IP]",
}


def label(kind: Kind) -> str:
    return _LABELS[kind]
