import pytest

from garim import Action, Kind, Policy, StreamMasker, mask, scan

LABEL = "[사설IP]"
GENERALIZE = Policy(actions={Kind.PRIVATE_IP: Action.GENERALIZE})


@pytest.mark.parametrize(
    ("text", "block"),
    [
        ("10.0.0.1", "10.0.0.0/8"),
        ("10.255.255.255", "10.0.0.0/8"),
        ("172.16.0.1", "172.16.0.0/12"),
        ("172.20.10.9", "172.16.0.0/12"),
        ("172.31.255.255", "172.16.0.0/12"),
        ("192.168.0.1", "192.168.0.0/16"),
        ("１０.0.0.1", "10.0.0.0/8"),
    ],
)
def test_private_address(text, block):
    assert mask(text).text == LABEL
    assert mask(text, GENERALIZE).text == f"[사설IP:{block}]"
    (finding,) = scan(text)
    assert (finding.kind, finding.score, finding.rule) == (Kind.PRIVATE_IP, 80, "private_ip")


@pytest.mark.parametrize(
    "text",
    [
        "172.15.0.1",
        "172.32.0.1",
        "192.169.0.1",
        "8.8.8.8",
        "10.0.0.256",
        "10.0.300.1",
        "10.0.0.1.5",
        "10.0.19045",
        "10.0.0",
        "10.0.0.01",
        "1.10.0.0.1",
        "110.0.0.1",
        "v10.0.0.1",
        "10-0-0-1",
        "10..0.0.1",
    ],
)
def test_not_a_private_address(text):
    assert mask(text).text == text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("http://192.168.0.1:8080/", f"http://{LABEL}:8080/"),
        ("10.0.0.0/8", f"{LABEL}/8"),
        ("서버는 10.0.0.1입니다.", f"서버는 {LABEL}입니다."),
        ("10.0.0.1.", f"{LABEL}."),
        ("10.0.0.1, 10.0.0.2", f"{LABEL}, {LABEL}"),
        ("계좌 10.0.0.1", f"계좌 {LABEL}"),
    ],
)
def test_surroundings_are_kept(text, expected):
    assert mask(text).text == expected


def test_address_range_with_a_hyphen_is_missed():
    """알고 있는 한계. 바로 옆이 `-숫자`면 더 긴 번호로 본다(설계 5.3절)."""
    text = "192.168.0.1-192.168.0.9"

    assert mask(text).text == text
    assert mask("192.168.0.1 - 192.168.0.9").text == f"{LABEL} - {LABEL}"


def test_last_octet_waits_for_the_next_digit():
    masker = StreamMasker()

    assert masker.feed("10.0.0.2").text == ""
    assert masker.feed("55").text == ""
    assert masker.feed(" ").text == f"{LABEL} "


def test_public_address_is_released_immediately():
    masker = StreamMasker(Policy(kinds=frozenset({Kind.PRIVATE_IP})))

    assert masker.feed("172.3").text == ""
    assert masker.feed("2").text == "172.32"
