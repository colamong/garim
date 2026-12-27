import pytest

from garim import Kind, Policy, mask, scan

LABEL = "[면허번호]"
LICENSE_ONLY = Policy(kinds=frozenset({Kind.DRIVER_LICENSE}))


@pytest.mark.parametrize(
    ("text", "expected", "score"),
    [
        ("11-90-000000-10", LABEL, 60),
        ("운전면허번호(11-90-000000-10)", f"운전면허번호({LABEL})", 80),
        ("면허증 28 90 000000 10을", f"면허증 {LABEL}을", 80),
        ("면허 1190-000000-10", f"면허 {LABEL}", 80),
        ("면허번호 119000000010", f"면허번호 {LABEL}", 80),
        ("계좌 말고 면허 11-90-000000-10", f"계좌 말고 면허 {LABEL}", 80),
    ],
)
def test_masked_with_score(text, expected, score):
    assert mask(text).text == expected
    (finding,) = scan(text)
    assert (finding.kind, finding.score, finding.rule) == (
        Kind.DRIVER_LICENSE,
        score,
        "driver_license",
    )


@pytest.mark.parametrize(
    "text",
    [
        "2612-000001-01",  # `연월-일련번호-순번`과 모양이 같다
        "119000000010",  # 이름표도 구분자도 없는 12자리
        "11-90000000-10",
        "면허 10-90-000000-10",
        "면허 29-90-000000-10",
        "면허 11-90-00000-10",
        "면허 11-90-000000-101",
        "면허 11-90-000000-10-1",
        "면허 1-11-90-000000-10",
        "면허 11.90.000000.10",
    ],
)
def test_not_a_license_number(text):
    assert mask(text, LICENSE_ONLY).text == text


def test_region_codes():
    accepted = {n for n in range(100) if scan(f"{n:02}-90-000000-10", LICENSE_ONLY)}

    assert accepted == set(range(11, 29))
