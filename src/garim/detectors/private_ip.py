"""사설 IPv4 주소. RFC 1918의 세 대역만 본다."""

from garim.detectors.base import Answer, Hit, NumberMatcher, Shape, Undecided, Window
from garim.model import Kind, Policy

SCORE = 80

_DOT = r"\."
_OCTET: Shape = [
    [
        ["2", "5", "[0-5]"],
        ["2", "[0-4]", "[0-9]"],
        ["1", "[0-9]", "[0-9]"],
        ["[1-9]", "[0-9]"],
        ["[0-9]"],
    ]
]
_16_TO_31: Shape = [[["1", "[6-9]"], ["2", "[0-9]"], ["3", "[01]"]]]
_NETWORKS: Shape = [
    [
        ["1", "0", _DOT, *_OCTET],
        ["1", "7", "2", _DOT, *_16_TO_31],
        ["1", "9", "2", _DOT, "1", "6", "8"],
    ]
]

_MATCHER = NumberMatcher({"private_ip": [*_NETWORKS, _DOT, *_OCTET, _DOT, *_OCTET]})

_BLOCKS = {"10": "10.0.0.0/8", "172": "172.16.0.0/12", "192": "192.168.0.0/16"}


class PrivateIpDetector:
    kind = Kind.PRIVATE_IP
    first = frozenset("1")

    def match(self, w: Window, policy: Policy) -> Answer:
        found = _MATCHER.match(w)
        if isinstance(found, Undecided):
            return found
        return Hit(found.end(), SCORE, "private_ip")


def network_block(address: str) -> str:
    """주소가 속한 RFC 1918 대역."""
    return _BLOCKS[address.partition(".")[0]]
