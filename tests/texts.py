"""시험용 무작위 문장. 맞는 번호, 조금 틀린 번호, 문맥 단어, 평범한 글을 섞는다."""

from random import Random

from tests import fakes

SEPARATORS = [
    *["-", "-", "-", " ", " ", " ", ".", "", "", "–", "\u00a0", "--", ")", ") ", "\t", "\n", ","],
    *["  ", " - ", "- ", " -", "   ", "-  "],
]
GLUE = ["", "", "", " ", " ", ",", "-", ".", "\n", "\t", "(", ")", "+", ":", "=", "/", "A", "_"]
WORDS = [
    *["주민번호 ", "주민등록번호: ", "외국인등록번호 ", "외국인번호 ", "생년월일 ", "주민", "번호"],
    *["계좌 ", "계좌이체 ", "신한은행 ", "우리 ", "하나은행 ", "입금 ", "통장: "],
    *["거래번호 ", "이체 거래번호 다시 불러 주세요. ", "주민 번호 ", "주문번호: ", "고객번호"],
    *["카드 ", "card: ", "CARD ", "creditCard ", "postcard ", "카드 뉴스 ", "메모리 카드 "],
    *["는 카드", " 카드 게임", " 카드뉴스", " 계좌 이체"],
    *["여권 ", "Passport: ", "면허증 ", "번 계좌로 ", "로 송금", " 신한은행 ", " (체크카드) "],
    *["은 여권번호 ", " PASSPORT", " 계좌이체 ", "(계좌", "\\n", "\\\\n", "\\t"],
    *[
        "\\",
        '\\"',
        "\\/",
        "\\b",
        "\\u",
        "\\u0",
        "\\uc8fc",
        "\\u003",
        "\\u002B",
        "\\u002b",
        "\\u003d",
        "\\u002F",
    ],
    *["전화 ", "입니다", "로 연락 주세요. ", "안녕하세요 ", "가", " 그리고 ", "。", "😀", "👩‍👩‍👧"],
    *[
        "hello ",
        "x",
        "https://example.com/?tel=",
        '{"phone":"',
        '"}',
        "**",
        "tel:",
        "v1.2.3 ",
        "@",
        "@mention ",
        "pkg@1.2.3 ",
    ],
    *["2026-12-26", "1588-0000", "٣", "²", "\u200b", "ᄌ\u116e"],
]
PHONE_AREAS = ["010", "011", "019", "02", "031", "064", "070", "0507", "050", "012", "080"]
PHONE_LEADS = ["", "", "", "(", "\\u002B82-", "+82", "+82-", "+82 ", "+", "82"]
PHONE_LEADS += ["0082-", "0082 ", "0082", "+82 (0)", "+82(0) ", "+82-0", "0082 - (0)"]


def _digits(rng: Random, count: int) -> str:
    return "".join(rng.choices("0123456789", k=count))


def _rrn(rng: Random) -> str:
    birth = f"{rng.randint(0, 99):02}{rng.randint(0, 13):02}{rng.randint(0, 32):02}"
    return birth + rng.choice(SEPARATORS) + str(rng.randint(0, 9)) + _digits(rng, 6)


def _phone(rng: Random) -> str:
    lead = rng.choice(PHONE_LEADS)
    area = rng.choice(PHONE_AREAS)
    if lead.startswith(("+", "\\", "0082")) and rng.random() < 0.8:
        area = area[1:]
    middle = _digits(rng, rng.choice([3, 4, 4, 4, 5]))
    last = _digits(rng, rng.choice([4, 4, 4, 4, 3, 5]))
    if rng.random() < 0.2:
        return lead + area + middle + last
    return lead + area + rng.choice(SEPARATORS) + middle + rng.choice(SEPARATORS) + last


CARD_SHAPES = [
    ("4", (4, 4, 4, 4)),
    ("4", (4, 4, 4, 4, 3)),
    ("55", (4, 4, 4, 4)),
    ("2500", (4, 4, 4, 4)),
    ("3530", (4, 4, 4, 4)),
    ("9", (4, 4, 4, 4)),
    ("62", (4, 4, 4, 4)),
    ("62", (4, 4, 4, 4, 1)),
    ("62", (4, 4, 4, 4, 2)),
    ("62", (4, 4, 4, 4, 3)),
    ("37", (4, 6, 5)),
    ("36", (4, 6, 4)),
    ("302", (4, 6, 4)),
    ("7", (4, 4, 4, 4)),
]


def _card(rng: Random) -> str:
    prefix, groups = rng.choice(CARD_SHAPES)
    number = prefix + _digits(rng, sum(groups) - len(prefix) - 1)
    # 끝자리 10개 중 하나만 Luhn을 통과한다. 통과하는 번호가 넉넉히 나오게 맞춘다.
    doubled = [int(ch) * (1 + (i % 2 == 0)) for i, ch in enumerate(reversed(number))]
    number += str(-sum(n // 10 + n % 10 for n in doubled) % 10 if rng.random() < 0.7 else 0)
    separator = rng.choice(SEPARATORS)
    parts = []
    for size in groups:
        parts.append(number[:size])
        number = number[size:]
    return separator.join(parts)


def _account(rng: Random) -> str:
    groups = rng.choice([(3, 3, 6), (6, 2, 6), (4, 2, 7), (3, 4, 4, 2), (3, 6), (10,), (6, 2, 7)])
    separator = rng.choice(["-", "-", "-", *SEPARATORS])
    return separator.join(_digits(rng, size) for size in groups)


def _account_list(rng: Random) -> str:
    gap = " " * rng.choice([0, 1, 30, 31, 32])
    return "계좌 " + f",{gap}".join(_account(rng) for _ in range(rng.randint(2, 4)))


def _license(rng: Random) -> str:
    parts = [str(rng.randint(9, 30)), *(_digits(rng, size) for size in (2, 6, 2))]
    return rng.choice(["-", "-", *SEPARATORS]).join(parts)


def _passport(rng: Random) -> str:
    letters = [rng.choice("MSRPxA") for _ in range(2)]
    shapes = [_digits(rng, 8), _digits(rng, 3) + letters[1] + _digits(rng, 4)]
    return letters[0] + rng.choice([*shapes, letters[1] + _digits(rng, 7), _digits(rng, 7)])


def _bank_account(rng: Random) -> str:
    groups = [(3, 2, 6), (3, 3, 6), (4, 3, 6), (6, 2, 6), (4, 2, 7), (3, 6, 5), (3, 4, 4, 2)]
    return "-".join(_digits(rng, size) for size in rng.choice([*groups, (4, 4, 4), (3, 2, 5)]))


def _private_key(rng: Random) -> str:
    kind = rng.choice(["", "RSA ", "EC ", "OPENSSH ", "PUBLIC "])
    line_break = rng.choice(["\n", "\\n", "\r\n", "\n  ", " ", ""])
    headers = rng.choice([[], [], ["Proc-Type: 4,ENCRYPTED", "DEK-Info: AES-128-CBC,AB01", ""]])
    width = rng.choice([1, 40, 64, 90])
    lines = ["".join(rng.choices("aB3+/", k=width)) for _ in range(rng.randint(0, 3))]
    last = "".join(rng.choices("aB3+/=", k=rng.randint(0, width)))
    end = rng.choice(["-----END ", f"-----END {kind}PRIVATE KEY-----", "OK"])
    return line_break.join([f"-----BEGIN {kind}PRIVATE KEY-----", *headers, *lines, last, end])


def _ip(rng: Random) -> str:
    network = rng.choice(["10.0", "10.255", "172.16", "172.31", "172.32", "192.168", "8.8", "10"])
    host = ".".join(str(rng.choice([0, 1, 9, 25, 99, 100, 255, 256, 300])) for _ in range(2))
    return network + rng.choice([".", ".", ".", ".", "-", ".."]) + host


def _secret(rng: Random) -> str:
    value = fakes.jwt(rng) if rng.random() < 0.1 else fakes.secret(rng.choice(fakes.NAMES), rng)
    if rng.random() < 0.2:
        return value[: rng.randint(1, len(value))]
    return value + "".join(rng.choices("aB9_-.", k=rng.choice([0, 0, 1, 2, 80])))


def _email(rng: Random) -> str:
    local = rng.choice(
        ["user", "a.b+c", "git", "digit", "x-1", "user\\u002btag", "010-0000-0000", "u" * 30]
    )
    host = rng.choice(["example", "mail.example", "sub-1.example", "localhost", "1.2", "a..b"])
    if rng.random() < 0.3:
        host = rng.choice(["1.2.3-rc", "v10.0.1", "2x", "1.5x", "22x", "1.2.a"])
    end = rng.choice([".com", ".co.kr", ".invalid", ".c", "", ".1", ".com.", "-", ".example" * 25])
    if rng.random() < 0.2:
        end = rng.choice([".png", ".jpg", ".webp", ".p", ".pdf"])
    return f"{local}@{host}{end}"


def _number(rng: Random) -> str:
    return _digits(rng, rng.choice([1, 2, 6, 7, 10, 11, 13, 14, 80]))


def _to_fullwidth(text: str) -> str:
    return "".join(chr(ord(ch) + 0xFEE0) if ch.isascii() and ch.isalnum() else ch for ch in text)


def random_text(rng: Random) -> str:
    parts = []
    for _ in range(rng.randint(1, 8)):
        make = rng.choice(
            [
                _rrn,
                _rrn,
                _phone,
                _phone,
                _card,
                _account,
                _account_list,
                _license,
                _passport,
                _bank_account,
                _private_key,
                _ip,
                _secret,
                _email,
                _number,
                *[None] * 6,
            ]
        )
        part = rng.choice(WORDS) if make is None else make(rng)
        if rng.random() < 0.05:
            part = _to_fullwidth(part)
        parts += [part, rng.choice(GLUE)]
    return "".join(parts)
