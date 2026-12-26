import pytest

from garim import Action, Kind, Policy, mask

GENERALIZE = Policy(
    thresholds={Kind.RRN: 0},
    actions={Kind.RRN: Action.GENERALIZE, Kind.PHONE: Action.GENERALIZE},
)


@pytest.mark.parametrize(
    ("gender", "century"),
    [(1, "19"), (2, "19"), (3, "20"), (4, "20"), (5, "19"), (6, "19"), (7, "20"), (8, "20")],
)
def test_birth_decade(gender, century):
    assert mask(f"900101-{gender}000001", GENERALIZE).text == f"[주민번호:{century}90년대생]"


def test_birth_decade_rounds_down_and_reads_fullwidth():
    assert mask("090101-3000001", GENERALIZE).text == "[주민번호:2000년대생]"
    assert mask("９９０１０１－３０００００１", GENERALIZE).text == "[주민번호:2090년대생]"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("010-0000-0000", "[휴대전화]"),
        ("+82-10-0000-0000", "[휴대전화]"),
        ("02)000-0000", "[유선전화]"),
        ("031-000-0000", "[유선전화]"),
        ("070-0000-0000", "[인터넷전화]"),
        ("0507-0000-0000", "[개인번호]"),
    ],
)
def test_phone_type(text, expected):
    assert mask(text, GENERALIZE).text == expected


def test_actions_are_chosen_per_kind():
    policy = Policy(actions={Kind.PHONE: Action.GENERALIZE})

    assert mask("900101-3000001 010-0000-0000", policy).text == "[주민번호] [휴대전화]"
