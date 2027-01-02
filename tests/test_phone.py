import pytest

from garim import Kind, Policy, StreamMasker, mask, scan

LABEL = "[전화번호]"
SHOW_ALL = Policy(thresholds={Kind.PHONE: 0, Kind.RRN: 0})


@pytest.mark.parametrize(
    ("text", "score"),
    [
        ("010-0000-0000", 80),
        ("01000000000", 60),
        ("010.0000.0000", 80),
        ("010 0000 0000", 80),
        ("010-00000000", 80),
        ("０１０－００００－００００", 80),
        ("02)000-0000", 80),
        ("02)0000000", 80),
        ("(031)000-0000", 80),
        ("(02) 000-0000", 80),
        ("02) 000-0000", 80),
        ("+82-10-0000-0000", 80),
        ("+82 10 0000 0000", 80),
        ("+821000000000", 60),
        ("+82-2-000-0000", 80),
        ("010  0000  0000", 60),
        ("010 - 0000 - 0000", 80),
        ("010- 0000 -0000", 80),
        ("(02)  000-0000", 60),
        ("0082-10-0000-0000", 80),
        ("0082 10 0000 0000", 80),
        ("0082 2 000 0000", 80),
        ("+82 (0)10-0000-0000", 80),
        ("+82(0)2-000-0000", 80),
        ("+82 (0) 10 0000 0000", 80),
        ("0082 (0)10 0000 0000", 80),
        ("+82-010-0000-0000", 80),
        ("+8201000000000", 60),
    ],
)
def test_masked_with_score(text, score):
    assert mask(text).text == LABEL
    (finding,) = scan(text)
    assert (finding.kind, finding.score) == (Kind.PHONE, score)


def test_hangul_right_after_the_number():
    assert mask("010-0000-0000입니다").text == f"{LABEL}입니다"


MOBILE_10_OR_11 = ["011", "016", "017", "018", "019"]
LANDLINE_10_OR_11 = [
    *["031", "032", "033", "041", "042", "043", "044"],
    *["051", "052", "053", "054", "055", "061", "062", "063", "064"],
]


@pytest.mark.parametrize(
    ("area", "lengths", "rule"),
    [
        ("010", {11}, "phone.mobile"),
        *[(area, {10, 11}, "phone.mobile") for area in MOBILE_10_OR_11],
        ("02", {9, 10}, "phone.landline"),
        *[(area, {10, 11}, "phone.landline") for area in LANDLINE_10_OR_11],
        ("070", {11}, "phone.internet"),
        *[(f"050{digit}", {11, 12}, "phone.personal") for digit in range(10)],
    ],
)
def test_area_codes_and_lengths(area, lengths, rule):
    accepted = {}
    for total in range(7, 15):
        rest = "0" * (total - len(area))
        for text in (area + rest, f"{area}-{rest[:-4]}-{rest[-4:]}", f"+82{area[1:]}{rest}"):
            for finding in scan(text, SHOW_ALL):
                assert (finding.start, finding.end) == (0, len(text))
                accepted.setdefault(total, []).append(finding.rule)

    assert accepted == {total: [rule] * 3 for total in lengths}


@pytest.mark.parametrize("area", ["012", "013", "014", "015", "034", "045", "056", "065", "080"])
def test_unlisted_area_codes(area):
    assert scan(f"{area}-000-0000", SHOW_ALL) == ()
    assert scan(f"{area}-0000-0000", SHOW_ALL) == ()


@pytest.mark.parametrize(
    "text",
    [
        "1588-0000",
        "010-000-000",
        "2026-12-26",
        "A01000000000",
        "01000000000A",
        "010-0000-0000-1",
        "1-010-0000-0000",
        "010-0000-0000.1",
        "010--0000-0000",
        "010-0000--0000",
        "010_0000_0000",
        "010   0000   0000",
        "010 . 0000 . 0000",
        "010\n0000\n0000",
        "010  000  000",
        "00821000000000",
        "82-10-0000-0000",
        "+82 (1)10-0000-0000",
        "+82-0010-0000-0000",
        "0.1.0",
        "8.8.8.8",
    ],
)
def test_not_a_phone_number(text):
    assert mask(text, SHOW_ALL).text == text


def test_parenthesis_around_the_whole_number_stays():
    assert mask("(010-0000-0000)").text == f"({LABEL})"
    assert mask("김가림(010-0000-0000)").text == f"김가림({LABEL})"


def test_released_as_soon_as_it_cannot_be_a_phone_number():
    masker = StreamMasker(Policy(kinds=frozenset({Kind.PHONE})))

    assert masker.feed("010-0000").text == ""
    assert masker.feed(" x").text == "010-0000 x"
