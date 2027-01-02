import pytest

from garim import Kind, Policy, StreamMasker, mask, scan

LABEL = "[계좌번호]"


@pytest.mark.parametrize(
    ("text", "expected", "scores"),
    [
        ("계좌 110-000-000001", f"계좌 {LABEL}", [70]),
        ("계좌 110000000001", f"계좌 {LABEL}", [60]),
        ("국민은행 000000-00-000001", f"국민은행 {LABEL}", [70]),
        ("110-000-000001 신한은행", f"{LABEL} 신한은행", [70]),
        ("110000000001 신한은행", f"{LABEL} 신한은행", [60]),
        ("110000000001번 계좌로", f"{LABEL}번 계좌로", [60]),
        ("110000000001(하나은행)", f"{LABEL}(하나은행)", [60]),
        ("110000000001로 송금", f"{LABEL}로 송금", [60]),
        ("110000000001 계좌", f"{LABEL} 계좌", [60]),
        ("110000000001 계좌이체 완료", "110000000001 계좌이체 완료", []),
        ("110000000001 계좌 이체 완료", "110000000001 계좌 이체 완료", []),
        ("110000000001 계좌 이용", f"{LABEL} 계좌 이용", [60]),
        ("110000000001 송금 완료", "110000000001 송금 완료", []),
        ("110000000001 우리 집", "110000000001 우리 집", []),
        (
            "계좌 110-000-000001, 110-000-000002, 110-000-000003",
            f"계좌 {LABEL}, {LABEL}, {LABEL}",
            [70, 70, 70],
        ),
        ("계좌이체 2026-12-26 010-0000-0000", "계좌이체 2026-12-26 [전화번호]", [80]),
        ("계좌 010-0000-0000", "계좌 [전화번호]", [80]),
        ("계좌 4111-1111-1111-1111", "계좌 [카드번호]", [80]),
        ("계좌이체 거래번호 482019375612", "계좌이체 거래번호 482019375612", []),
        (
            "계좌 110-000-000001거래번호를 확인하세요 110-000-000002",
            f"계좌 {LABEL}거래번호를 확인하세요 110-000-000002",
            [70],
        ),
        (
            "110-000-000001, 260102 - 3500001, 110000000002",  # 날짜와 금액이 체크섬에 맞음
            f"{LABEL}, 260102 - 3500001, {LABEL}",
            [50, 60],
        ),
        ("계좌이체 확인 482019375612", f"계좌이체 확인 {LABEL}", [60]),
        ("계좌 110-000-000001입니다.", f"계좌 {LABEL}입니다.", [70]),
        ("계좌 １１０－０００－０００００１", f"계좌 {LABEL}", [70]),
        ("계좌 110 000 000001", f"계좌 {LABEL}", [70]),
        ("계좌  110  000  000001", f"계좌  {LABEL}", [60]),
        ("계좌 110 - 000 - 000001", f"계좌 {LABEL}", [60]),
        ("농협 301-0000-0000 01입니다", f"농협 {LABEL}입니다", [70]),
        ("계좌 301-0000-0000 입금", f"계좌 {LABEL} 입금", [70]),
        ("301-0000-0000 신한은행", f"{LABEL} 신한은행", [70]),
        ("계좌 301-0000-0000 - 12건", f"계좌 {LABEL} - 12건", [70]),
        ("계좌 11000000000 12월", f"계좌 {LABEL} 12월", [60]),
        ("입금 2026 01 1500000원", "입금 2026 01 1500000원", []),
        ("계좌 2026 01 1500000원", "계좌 2026 01 1500000원", []),
        ("입금 202601 12 150000원", "입금 202601 12 150000원", []),
        ("계좌 입금 202601 12 150000원", "계좌 입금 202601 12 150000원", []),
        ("신한카드 202601 12 150000원", "신한카드 202601 12 150000원", []),
        ("계좌이체 110 000 000001", f"계좌이체 {LABEL}", [70]),
        ("계좌 1000 00 0000001", f"계좌 {LABEL}", [70]),
        ("계좌 잔액 300000 150000원", "계좌 잔액 300000 150000원", []),
        ("110-000-000001 입금 202601 12 150000", f"{LABEL} 입금 202601 12 150000", [50]),
        ("국민은행 000000 00 000001 홍길동", f"국민은행 {LABEL} 홍길동", [70]),
        ("농협 301 0000 0000 01입니다", f"농협 {LABEL}입니다", [70]),
        ("계좌 110-000-000001, 110 000 000002", f"계좌 {LABEL}, {LABEL}", [70, 70]),
        ("계좌이체 거래번호 110 000 000001", "계좌이체 거래번호 110 000 000001", []),
        ("입금 2026 12 26 1500000", "입금 2026 12 26 1500000", []),
        ("입금 300 000원", "입금 300 000원", []),
        ("송금 1 000 000 000원", "송금 1 000 000 000원", []),
    ],
)
def test_masking(text, expected, scores):
    assert mask(text).text == expected
    assert [finding.score for finding in scan(text)] == scores


def test_rule_name_and_kind():
    (finding,) = scan("계좌 110-000-000001")

    assert (finding.kind, finding.rule) == (Kind.ACCOUNT, "account")


@pytest.mark.parametrize("separator", ["", "-"])
def test_ten_to_fourteen_digits(separator):
    accepted = {n for n in range(8, 18) if scan(f"통장 1{separator}" + "0" * (n - 1), ACCOUNT_ONLY)}

    assert accepted == {10, 11, 12, 13, 14}


ACCOUNT_ONLY = Policy(kinds=frozenset({Kind.ACCOUNT}))


@pytest.mark.parametrize(
    "number",
    [
        "110   000   000001",
        "1100 00 000001",
        "110.000.000001",
        "110--000-000001",
        "A110-000-000001",
        "110-000-000001A",
        "110-000-0000010000",
        "110-000-000001.5",
        "2026-12-26",
    ],
)
def test_not_an_account_number(number):
    text = f"계좌 {number}"

    assert mask(text, ACCOUNT_ONLY).text == text


@pytest.mark.parametrize(
    "word",
    [
        *["계좌", "통장", "입금", "송금", "이체", "국민은행", "신한", "우리은행", "하나은행"],
        *["농협", "기업은행", "카카오뱅크", "토스뱅크", "케이뱅크", "새마을", "신협", "우체국"],
        *["수협", "부산은행", "대구은행", "광주은행", "전북은행", "경남은행", "제주은행"],
        *["SC제일", "씨티"],
    ],
)
def test_context_words(word):
    assert mask(f"{word} 110-000-000001").text == f"{word} {LABEL}"


@pytest.mark.parametrize("word", ["", "우리", "하나", "국민", "기업", "번호", "부산"])
def test_everyday_words_are_not_context(word):
    text = f"{word} 110000000001"

    assert mask(text).text == text


@pytest.mark.parametrize(
    "number",
    [
        *("000-00-000001", "110-000-000001", "1002-000-000001", "000000-00-000001"),
        *("3333-00-0000001", "000-000000-00001", "301-0000-0000-01"),
    ],
)
def test_bank_grouping_is_enough_without_a_word(number):
    (finding,) = scan(f"보내실 곳은 {number}입니다")

    assert (finding.kind, finding.score) == (Kind.ACCOUNT, 50)
    assert not scan(f"보내실 곳은 {number}입니다", Policy(thresholds={Kind.ACCOUNT: 51}))


@pytest.mark.parametrize(
    "number",
    [
        *("0000-0000-0000", "0000-0000-00", "00000-0000-0000"),  # 송장, 등기
        *("000-00-00001", "0000000000-01", "978-89-000000-0-1"),  # 사업자번호, ISBN
    ],
)
def test_other_groupings_need_a_word(number):
    assert not scan(f"보내실 곳은 {number}입니다", ACCOUNT_ONLY)


@pytest.mark.parametrize(
    "name", ["접수 코드 ", "문의번호: ", "택배 ", "물류 접수 ", "예약 번호는 ", "반품 송장 "]
)
def test_bank_grouping_with_another_name_is_not_an_account(name):
    assert not scan(name + "123-45-678901")
    assert scan(name + "계좌 123-45-678901")
    assert scan(name + "123-45-678901 신한은행")


def test_context_word_must_fit_in_32_characters_on_the_left():
    assert scan("계좌" + " " * 30 + "110000000001")
    assert not scan("계좌" + " " * 31 + "110000000001")


def test_previous_account_counts_as_context_within_32_characters():
    first = "계좌 110-000-000001"

    assert len(scan(first + "," + " " * 31 + "110000000002")) == 2
    assert len(scan(first + "," + " " * 32 + "110000000002")) == 1


def test_previous_item_of_another_kind_is_not_context():
    text = "010-0000-0000, 110000000002"

    assert mask(text).text == "[전화번호], 110000000002"


@pytest.mark.parametrize("name", ["고객번호", "거래번호", "승인번호", "주문 번호", "송장 번호"])
def test_other_number_names_right_before_the_number(name):
    number = "110-000-000001"

    assert not scan(f"계좌이체 {name}: {number}")
    assert not scan(f"{name} 계좌 {number}")
    assert len(scan(f"계좌 {number}, {name} {number}")) == 1


@pytest.mark.parametrize("name", ["고객번호", "거래번호", "승인번호", "주문번호", "송장번호"])
def test_account_word_that_names_another_number_is_not_context(name):
    """`이체 거래번호`의 `이체`는 거래번호를 꾸미는 말이다. 번호와 떨어져 있어도 같다."""
    number = "110-000-000001"

    assert not scan(f"이체 {name} 다시 불러 주시겠어요? {number}")
    assert not scan(f"계좌 {number}, 이체 {name} 알려 주세요. {number}")[1:]
    assert scan(f"{name} 말고 계좌를 불러 주시겠어요? {number}")


def test_number_is_held_only_while_it_can_still_be_an_account():
    masker = StreamMasker(ACCOUNT_ONLY)

    assert masker.feed("금액 110-000").text == "금액 "
    assert masker.feed("원").text == "110-000원"
    assert masker.feed("110000000001").text == ""
    assert masker.feed(" ").text == ""
    assert masker.feed("완료").text == "110000000001 완료"


@pytest.mark.parametrize("text", ["보내실 곳은 110 000 000001", "110 000 000001 신한은행"])
def test_spaced_number_needs_a_word_before_it(text):
    assert mask(text).text == text


def test_ordinary_numbers_with_spaces_are_not_held():
    """띄어 쓴 계좌는 앞에 단어가 있을 때만 기다린다."""
    masker = StreamMasker(ACCOUNT_ONLY)

    assert masker.feed("참석자 110 ").text == "참석자 110 "
