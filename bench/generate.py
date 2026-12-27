"""정확도 측정용 합성 데이터(설계 9.1절).

검출 규칙을 가져다 쓰지 않고 실제로 쓰이는 형식을 기준으로 값을 만든다. 실제 사람의 값과
겹치지 않게 주민번호는 2090년대 출생, 전화번호는 0으로 시작하는 국번만 쓴다. 010-0XXX 는
배정하지 않는 대역이다(news.bizwatch.co.kr/article/mobile/2018/11/07/0008). 카드와 계좌는
배정되지 않은 대역을 확인할 공식 자료를 찾지 못했다.
"""

import base64
import hashlib
import ipaddress
import json
import string
from collections.abc import Callable, Iterable, Iterator
from datetime import date, timedelta
from pathlib import Path
from random import Random
from typing import Literal, NamedTuple

from garim import Kind

Split = Literal["tune", "test"]

SEEDS: dict[Split, int] = {"tune": 20261226, "test": 20261228}
# 2090년대 출생만 쓰므로 체크섬 제도가 바뀐 날도 옮겨서 변경 전후를 모두 만든다.
REFORM_DATE = date(2095, 10, 5)

_BENCH = Path(__file__).parent
DATASET_PATH = _BENCH / "results" / "dataset.json"
DATA_DIR = _BENCH / "data"

ALNUM = string.ascii_letters + string.digits
URL_SAFE = ALNUM + "_-"
HEX = "0123456789abcdef"


class Gold(NamedTuple):
    kind: Kind
    start: int
    end: int


class Sample(NamedTuple):
    text: str
    gold: tuple[Gold, ...]
    group: str  # 항목/gold 또는 fake/묶음


class Templates(NamedTuple):
    before: tuple[str, ...]
    after: tuple[str, ...]
    bare: tuple[str, ...]


Position = Literal["before", "after", "bare"]


def load_templates(split: Split) -> Templates:
    lines = (_BENCH / "templates" / f"{split}.txt").read_text().splitlines()
    templates = [
        line.replace("\\n", "\n").replace("\\t", "\t")
        for line in lines
        if line and not line.startswith("# ")
    ]
    grouped: dict[Position, list[str]] = {"before": [], "after": [], "bare": []}
    for template in templates:
        label = template.find("{label}")
        position = (
            "bare" if label < 0 else "before" if label < template.index("{value}") else "after"
        )
        grouped[position].append(template)
    return Templates(**{position: tuple(group) for position, group in grouped.items()})


def generate(split: Split, seed: int) -> Iterator[Sample]:
    """항목마다 정답 300건과 가짜 300건."""
    rng = Random(seed)
    templates = load_templates(split)
    names = _LABELS[split]
    for kind in Kind:
        for group, count, position, make in _GOLD[kind]:
            for index in range(count):
                value = make(rng, index)
                text, start = _fill(rng, templates, position, rng.choice(names[kind.value]), value)
                gold = Gold(kind, start, start + len(value))
                yield Sample(text, (gold,), f"{kind.value}/gold/{group}")
        for group, count, make in _FAKE[kind]:
            position = "before" if kind is Kind.ACCOUNT else None
            label_names = names.get(f"{kind.value}/{group}") or names[group]
            for index in range(count):
                label = rng.choice(label_names)
                text, _ = _fill(rng, templates, position, label, make(rng, index))
                yield Sample(text, (), f"{kind.value}/fake/{group}")


def value_makers() -> dict[Kind, "Maker"]:
    """항목마다 정답 값을 만드는 함수 하나."""
    return {kind: groups[0][-1] for kind, groups in _GOLD.items()}


def digest(samples: Iterable[Sample]) -> str:
    sha256 = hashlib.sha256()
    for sample in samples:
        sha256.update(_to_json(sample).encode() + b"\n")
    return sha256.hexdigest()


def run() -> dict[str, object]:
    """데이터를 `bench/data`에 쓰고 시드와 해시를 기록한다."""
    DATA_DIR.mkdir(exist_ok=True)
    recorded = {}
    for split, seed in SEEDS.items():
        samples = list(generate(split, seed))
        lines = "".join(_to_json(sample) + "\n" for sample in samples)
        (DATA_DIR / f"{split}.jsonl").write_text(lines)
        recorded[split] = {"seed": seed, "samples": len(samples), "sha256": digest(samples)}
    DATASET_PATH.write_text(json.dumps(recorded, indent=2) + "\n")
    return recorded


def _to_json(sample: Sample) -> str:
    gold = [[item.kind.value, item.start, item.end] for item in sample.gold]
    return json.dumps(
        {"text": sample.text, "gold": gold, "group": sample.group}, ensure_ascii=False
    )


def _fill(
    rng: Random, templates: Templates, position: Position | None, label: str, value: str
) -> tuple[str, int]:
    if position is None:
        position = rng.choices(["before", "after", "bare"], weights=[60, 15, 25])[0]
    template = rng.choice(getattr(templates, position)).replace("{label}", label)
    start = template.index("{value}")
    return template.replace("{value}", value), start


# --- 값 만들기. 함수는 (rng, 묶음 안의 순번)을 받는다 ---

Maker = Callable[[Random, int], str]


def _digits(rng: Random, count: int) -> str:
    return "".join(rng.choices(string.digits, k=count))


def _text(rng: Random, alphabet: str, count: int) -> str:
    return "".join(rng.choices(alphabet, k=count))


def _grouped(number: str, sizes: Iterable[int], separator: str) -> str:
    parts, start = [], 0
    for size in sizes:
        parts.append(number[start : start + size])
        start += size
    return separator.join(parts)


def _day(rng: Random, first: date, last: date) -> date:
    return first + timedelta(days=rng.randrange((last - first).days + 1))


def _recent_day(rng: Random) -> date:
    return _day(rng, date(2024, 1, 1), date(2026, 12, 26))


def _rrn_check_digit(first_twelve: str, foreigner: bool) -> int:
    total = sum(int(digit) * (2 + index % 8) for index, digit in enumerate(first_twelve))
    return (11 - total % 11 + 2 * foreigner) % 10


def _rrn(separated: bool) -> Maker:
    def make(rng: Random, index: int) -> str:
        after_reform = index % 5 == 0
        if after_reform:
            birth = _day(rng, REFORM_DATE, date(2099, 12, 31))
        else:
            birth = _day(rng, date(2090, 1, 1), REFORM_DATE - timedelta(days=1))
        foreigner = rng.random() < 0.1
        front = birth.strftime("%y%m%d")
        back = rng.choice("78" if foreigner else "34") + _digits(rng, 5)
        # 변경일 뒤에는 뒷자리가 임의 번호라 체크섬이 없다.
        check = rng.randrange(10) if after_reform else _rrn_check_digit(front + back, foreigner)
        separator = rng.choices(["-", " "], weights=[9, 1])[0] if separated else ""
        return f"{front}{separator}{back}{check}"

    return make


def _luhn_check_digit(payload: str) -> int:
    doubled = "".join(str(int(digit) * 2) for digit in payload[::-2])
    return -sum(map(int, payload[-2::-2] + doubled)) % 10


_CARDS = [
    ("4", (4, 4, 4, 4), 30),
    ("5", (4, 4, 4, 4), 25),
    ("9", (4, 4, 4, 4), 20),
    ("35", (4, 4, 4, 4), 8),
    ("62", (4, 4, 4, 4), 7),
    ("37", (4, 6, 5), 7),
    ("36", (4, 6, 4), 3),
]


def _card_payload(rng: Random) -> tuple[str, tuple[int, ...]]:
    head, sizes = rng.choices([(h, s) for h, s, _ in _CARDS], [w for *_, w in _CARDS])[0]
    if head == "5":
        head += rng.choice("12345")
    if head == "35":
        head += str(rng.randint(28, 89))
    return head + _digits(rng, sum(sizes) - len(head) - 1), sizes


def _card_separator(rng: Random) -> str:
    return rng.choices(["-", " ", ""], weights=[50, 20, 30])[0]


def _card(rng: Random, _: int) -> str:
    payload, sizes = _card_payload(rng)
    number = f"{payload}{_luhn_check_digit(payload)}"
    return _grouped(number, sizes, _card_separator(rng))


def _wrong_card(rng: Random, separator: str) -> str:
    payload, sizes = _card_payload(rng)
    wrong = (_luhn_check_digit(payload) + rng.randint(1, 9)) % 10
    return _grouped(f"{payload}{wrong}", sizes, separator)


def _bad_card(rng: Random, _: int) -> str:
    return _wrong_card(rng, _card_separator(rng))


def _mistyped_card(rng: Random, _: int) -> str:
    return _wrong_card(rng, rng.choice("- "))


_AREAS = [
    (["010"], [4], 57),
    (["011", "016", "017", "018", "019"], [3, 4], 3),
    (["02"], [3, 4], 12),
    (["031", "032", "041", "042", "051", "053", "062", "064"], [3, 4], 13),
    (["070"], [4], 8),
    (["0502", "0505", "0507"], [3, 4], 7),
]


def _phone_parts(rng: Random) -> tuple[str, str, str]:
    areas, sizes = rng.choices([(a, s) for a, s, _ in _AREAS], [w for *_, w in _AREAS])[0]
    # 0으로 시작하는 국번은 가입자에게 배정하지 않는다.
    return rng.choice(areas), "0" + _digits(rng, rng.choice(sizes) - 1), _digits(rng, 4)


def _phone(rng: Random, _: int) -> str:
    area, exchange, line = _phone_parts(rng)
    style = rng.choices(["-", "", " ", ".", "+82", ")"], weights=[55, 20, 8, 5, 7, 5])[0]
    if style == "+82":
        separator = rng.choice(["-", " "])
        return separator.join(["+82", area[1:], exchange, line])
    if style == ")":
        opening = rng.choice(["", "("])
        return f"{opening}{area}){rng.choice(['', ' '])}{exchange}-{line}"
    return style.join([area, exchange, line])


def _short_phone(rng: Random, _: int) -> str:
    area = rng.choice(["010", "010", "070", "02"])
    exchange = "0" + _digits(rng, 2 if area == "02" else 3)
    line = _digits(rng, rng.choice([2, 3]))
    return rng.choice(["-", "-", ""]).join([area, exchange, line])


# 은행마다 다른 묶음. 지점 자리는 0으로 채운다.
_ACCOUNTS = [
    ("110000", (3, 3, 6)),
    ("00000000", (6, 2, 6)),
    ("1002000", (4, 3, 6)),
    ("3010000", (3, 4, 4, 2)),
    ("333300", (4, 2, 7)),
    ("10000000", (4, 4, 4)),
    ("000000", (3, 6, 5)),
    ("000000", (3, 6, 2, 3)),
    ("00000", (3, 2, 6)),
]


def _account(rng: Random, _: int) -> str:
    head, sizes = rng.choice(_ACCOUNTS)
    number = head + _digits(rng, sum(sizes) - len(head))
    return _grouped(number, sizes, rng.choices(["-", ""], weights=[7, 3])[0])


def _driver_license(separated: bool) -> Maker:
    def make(rng: Random, _: int) -> str:
        # 발급되지 않은 번호를 확인할 공식 자료를 찾지 못해 일련번호를 000으로 시작한다.
        number = f"{rng.randint(11, 28)}{_digits(rng, 2)}000{_digits(rng, 5)}"
        return _grouped(number, (2, 2, 6, 2), "-" if separated else "")

    return make


def _passport(rng: Random, index: int) -> str:
    if index % 2:
        return f"M0{_digits(rng, 2)}{rng.choice(string.ascii_uppercase)}{_digits(rng, 4)}"
    return f"{rng.choice('MSR')}0{_digits(rng, 7)}"


def _product_code(rng: Random, _: int) -> str:
    return rng.choice(string.ascii_uppercase) + _digits(rng, 8)


def _serial_number(rng: Random, _: int) -> str:
    return _text(rng, string.ascii_uppercase, 2) + _digits(rng, 7)


def _booking_code(rng: Random, _: int) -> str:
    return _text(rng, string.ascii_uppercase + string.digits, 6)


def _bank_shaped(rng: Random, _: int) -> str:
    """은행 계좌와 묶음이 같은 다른 번호."""
    sizes = rng.choice([(3, 2, 6), (3, 3, 6), (4, 3, 6), (6, 2, 6)])
    return _grouped(_digits(rng, sum(sizes)), sizes, "-")


def _amount(rng: Random, _: int) -> str:
    amount = rng.randint(1, 9999) * 10 ** rng.randint(1, 5)
    return rng.choice([f"{amount:,}원", f"{amount}원", f"{amount:,}"])


def _date_text(rng: Random, _: int) -> str:
    day = _recent_day(rng)
    clock = f" {rng.randrange(24):02}:{rng.randrange(60):02}"
    form = rng.choice(["%Y-%m-%d", "%Y.%m.%d", "%Y%m%d", "%y-%m-%d", "%Y/%m/%d"])
    return day.strftime(form) + rng.choice(["", "", clock])


def _version(rng: Random, _: int) -> str:
    numbers = ".".join(str(rng.choice([0, 1, 2, 5, 10, 14, 24, 128])) for _ in range(3))
    return rng.choice(["", "v"]) + numbers + rng.choice(["", "", "", "-beta.2", "-rc1"])


def _date_or_version(rng: Random, index: int) -> str:
    return _date_text(rng, index) if index % 2 else _version(rng, index)


def _barcode(rng: Random, _: int) -> str:
    payload = "880" + _digits(rng, 9)
    total = sum(int(digit) * (3 if index % 2 else 1) for index, digit in enumerate(payload))
    return f"{payload}{-total % 10}"


def _dated_order(rng: Random, _: int) -> str:
    return _recent_day(rng).strftime("%y%m%d") + _digits(rng, 7)


def _number(count: int) -> Maker:
    return lambda rng, _: rng.choice("123456789") + _digits(rng, count - 1)


def _registered_mail(rng: Random, _: int) -> str:
    return _grouped(rng.choice("16") + _digits(rng, 12), (5, 4, 4), rng.choice(["-", ""]))


def _invoice(rng: Random, _: int) -> str:
    sizes = rng.choice([(4, 4, 4), (4, 4, 2), (4, 4, 4, 2)])
    number = rng.choice("123456789") + _digits(rng, sum(sizes) - 1)
    return _grouped(number, sizes, rng.choice(["-", ""]))


def _service_number(rng: Random, _: int) -> str:
    head = rng.choice(["1588", "1577", "1544", "1600", "1644", "1670", "1899"])
    return f"{head}{rng.choice(['-', '-', ''])}{_digits(rng, 4)}"


def _private_ip(rng: Random, _: int) -> str:
    network = rng.choice(
        [
            f"10.{rng.randrange(256)}",
            f"172.{rng.randint(16, 31)}",
            "192.168",
        ]
    )
    return f"{network}.{rng.randrange(256)}.{rng.randrange(256)}"


def _public_ip(rng: Random, _: int) -> str:
    while True:
        address = ipaddress.IPv4Address(rng.randrange(1 << 24, 224 << 24))
        if address.is_global:
            return str(address)


def _out_of_range_ip(rng: Random, _: int) -> str:
    parts = rng.choice([["10", "0"], ["172", "16"], ["192", "168"]])
    parts = [*parts, str(rng.randrange(256)), str(rng.randrange(256))]
    parts[rng.choice([2, 3])] = str(rng.randint(256, 999))
    return ".".join(parts)


def _other_part_version(rng: Random, index: int) -> str:
    tail = [str(rng.randrange(256)) for _ in range(3)]
    if index % 2:
        return ".".join(["10", str(rng.randrange(20)), str(rng.randrange(20_000))])
    return ".".join([rng.choice(["10.0", "192.168"]), *tail])


def _four_part_version(rng: Random, _: int) -> str:
    """앞자리를 고르게 뽑는다. 사설 대역과 모양이 같은 버전을 일부러 넣거나 빼지 않는다."""
    build = rng.choice([rng.randrange(256), rng.randrange(20_000)])
    return f"{rng.randint(1, 30)}.{rng.randrange(30)}.{build}.{rng.randrange(256)}"


_FIRST = ["minsu", "jiyoung", "kim.hana", "s.lee", "dev", "park_jh", "cs-team", "yuna93", "h.choi"]
_HOSTS = [
    "example.com",
    "example.com",
    "mail.example.com",
    "kr.example.com",
    "company.invalid",
    "shop-mall.invalid",
    "mail.school.invalid",
]


def _email(rng: Random, _: int) -> str:
    suffix = rng.choice(["", "", _digits(rng, 2), "+shop"])
    return f"{rng.choice(_FIRST)}{suffix}@{rng.choice(_HOSTS)}"


def _mention(rng: Random, _: int) -> str:
    return f"@{rng.choice(_FIRST)}{rng.choice(['', '', _digits(rng, 2)])}"


def _package(rng: Random, _: int) -> str:
    name = rng.choice(["react", "lodash", "@types/node", "next", "vite", "typescript", "left-pad"])
    numbers = ".".join(str(rng.randrange(30)) for _ in range(3))
    canary = f"-canary.{_text(rng, HEX, 8)}"
    suffixes = ["", "", "", "-rc.1", "-beta.3", "-alpha.0", "-alpha.beta", "-next.final", canary]
    return f"{name}@{numbers}{rng.choice(suffixes)}"


def _scaled_image(rng: Random, _: int) -> str:
    name = rng.choice(["icon", "logo", "btn_close", "bg-main", "banner01", "assets/img/profile"])
    extension = rng.choice(["png", "png", "png", "jpg", "webp"])
    return f"{name}@{rng.choice(['2x', '2x', '3x', '1.5x'])}.{extension}"


def _git_address(rng: Random, _: int) -> str:
    host = rng.choice(["github.com", "gitlab.com", "bitbucket.org", "git.example.com"])
    project = rng.choice(["app", "web-client", "infra", "docs"])
    if rng.random() < 0.2:
        return f"ssh://git@{host}/team/{project}.git"
    return f"git@{host}:team/{project}.git"


def _dotless_host(rng: Random, _: int) -> str:
    user = rng.choice(["root", "admin", "deploy", "ubuntu", "postgres"])
    return f"{user}@{rng.choice(['localhost', 'db01', 'build-server', 'bastion', 'node3'])}"


_CSS_WORDS = ["fading", "circle", "cube", "grid", "folding", "wave", "chasing", "dots", "bounce"]
_CSS_WORDS += ["wrapper", "container", "primary", "button", "loading", "item", "header", "active"]


def _css_name(rng: Random, _: int) -> str:
    return "-".join(["sk", *rng.sample(_CSS_WORDS, rng.randint(2, 6))])


def _uuid(rng: Random, _: int) -> str:
    variant = f"4{_text(rng, HEX, 3)}-{rng.choice('89ab')}{_text(rng, HEX, 3)}"
    return f"{_text(rng, HEX, 8)}-{_text(rng, HEX, 4)}-{variant}-{_text(rng, HEX, 12)}"


def _file_hash(rng: Random, _: int) -> str:
    return _text(rng, HEX, rng.choice([32, 64]))


def _short_base64(rng: Random, _: int) -> str:
    raw = bytes(rng.randrange(256) for _ in range(rng.randint(6, 18)))
    return base64.b64encode(raw).decode()


def _jwt(rng: Random) -> str:
    header = {"alg": rng.choice(["HS256", "RS256"]), "typ": "JWT"}
    payload = {"sub": _digits(rng, 10), "iat": 1_798_000_000 + rng.randrange(10**6)}
    parts = [json.dumps(part, separators=(",", ":")).encode() for part in (header, payload)]
    encoded = [base64.urlsafe_b64encode(part).decode().rstrip("=") for part in parts]
    return ".".join([*encoded, _text(rng, URL_SAFE, 43)])


def _openai(rng: Random) -> str:
    size, head = rng.choice([(20, "sk-"), (74, "sk-proj-"), (74, "sk-svcacct-")])
    alphabet = ALNUM if size == 20 else URL_SAFE
    return f"{head}{_text(rng, alphabet, size)}T3BlbkFJ{_text(rng, alphabet, size)}"


def _github(rng: Random) -> str:
    if rng.random() < 0.3:
        return f"github_pat_{_text(rng, ALNUM, 22)}_{_text(rng, ALNUM, 59)}"
    return f"gh{rng.choice('pousr')}_{_text(rng, ALNUM, 36)}"


def _slack(rng: Random) -> str:
    if rng.random() < 0.2:
        app = rng.choice(string.ascii_uppercase) + _text(rng, string.ascii_uppercase, 10)
        return f"xapp-1-{app}-{_digits(rng, 13)}-{_text(rng, HEX, 64)}"
    return f"xox{rng.choice('bp')}-{_digits(rng, 12)}-{_digits(rng, 12)}-{_text(rng, ALNUM, 24)}"


# 서비스마다 실제로 쓰이는 길이. 완성된 값은 저장소에 두지 않고 실행할 때 만든다.
_SECRETS: list[Callable[[Random], str]] = [
    lambda rng: rng.choice(["AKIA", "ASIA"]) + _text(rng, string.ascii_uppercase + "234567", 16),
    _github,
    _openai,
    lambda rng: f"sk-ant-api03-{_text(rng, URL_SAFE, 93)}AA",
    lambda rng: "AIza" + _text(rng, URL_SAFE, 35),
    _slack,
    _jwt,
]


def _secret(rng: Random, index: int) -> str:
    return _SECRETS[index % len(_SECRETS)](rng)


# --- 묶음 구성(설계 9.1절) ---

_GOLD: dict[Kind, list[tuple[str, int, Position | None, Maker]]] = {
    Kind.SECRET: [("all", 300, None, _secret)],
    Kind.EMAIL: [("all", 300, None, _email)],
    Kind.RRN: [
        ("separator", 210, None, _rrn(separated=True)),
        ("word", 60, "before", _rrn(separated=False)),
        ("bare", 30, "bare", _rrn(separated=False)),
    ],
    Kind.CARD: [("all", 270, None, _card), ("mistyped", 30, "before", _mistyped_card)],
    Kind.PHONE: [("all", 300, None, _phone)],
    Kind.DRIVER_LICENSE: [
        ("separator", 270, None, _driver_license(separated=True)),
        ("word", 30, "before", _driver_license(separated=False)),
    ],
    Kind.PASSPORT: [
        ("before", 240, "before", _passport),
        ("after", 30, "after", _passport),
        ("bare", 30, "bare", _passport),
    ],
    Kind.ACCOUNT: [("before", 270, "before", _account), ("after", 30, "after", _account)],
    Kind.PRIVATE_IP: [("all", 300, None, _private_ip)],
}

_FAKE: dict[Kind, list[tuple[str, int, Maker]]] = {
    Kind.SECRET: [
        ("commit", 60, lambda rng, _: _text(rng, HEX, 40)),
        ("uuid", 60, _uuid),
        ("file_hash", 60, _file_hash),
        ("css_name", 60, _css_name),
        ("short_base64", 60, _short_base64),
    ],
    Kind.EMAIL: [
        ("mention", 60, _mention),
        ("package", 60, _package),
        ("asset", 60, _scaled_image),
        ("git", 60, _git_address),
        ("dotless_host", 60, _dotless_host),
    ],
    Kind.RRN: [
        ("barcode", 50, _barcode),
        ("order", 50, _dated_order),
        ("invoice", 50, _registered_mail),
        ("date_version", 50, _date_or_version),
        ("customer", 50, _number(13)),
        ("bad_card", 50, _bad_card),
    ],
    Kind.CARD: [
        ("bad_luhn", 100, _bad_card),
        ("order", 100, _number(16)),
        ("invoice", 70, _invoice),
        ("other_card", 30, _mistyped_card),
    ],
    Kind.PHONE: [
        ("service", 75, _service_number),
        ("date", 75, _date_text),
        ("version", 75, _version),
        ("short", 75, _short_phone),
    ],
    Kind.DRIVER_LICENSE: [
        ("order", 100, _number(12)),
        ("invoice", 100, _invoice),
        ("date_version", 100, _date_or_version),
    ],
    Kind.PASSPORT: [
        ("product", 100, _product_code),
        ("serial", 100, _serial_number),
        ("booking", 100, _booking_code),
    ],
    Kind.ACCOUNT: [
        ("bank_shaped", 15, _bank_shaped),
        ("amount", 42, _amount),
        ("date", 57, _date_text),
        ("approval", 57, _number(8)),
        ("customer", 57, _number(12)),
        ("transaction", 57, _number(12)),
        ("unnamed_transaction", 15, _number(12)),
    ],
    Kind.PRIVATE_IP: [
        ("public", 75, _public_ip),
        ("out_of_range", 75, _out_of_range_ip),
        ("version", 75, _other_part_version),
        ("four_part_version", 75, _four_part_version),
    ],
}

# 이름표. 시험용에는 조정용에 없는 표현을 섞는다. `항목/묶음`이 있으면 그것을 먼저 쓴다.
_LABELS: dict[Split, dict[str, list[str]]] = {
    "tune": {
        "secret": ["API 키", "토큰", "access key", "비밀 키"],
        "email": ["이메일", "메일 주소", "연락 메일"],
        "rrn": ["주민번호", "주민등록번호", "외국인등록번호", "주민 번호"],
        "card": ["카드번호", "결제 카드", "신용카드 번호"],
        "driver_license": ["운전면허", "면허번호"],
        "passport": ["여권번호", "여권"],
        "product": ["상품 코드", "모델명"],
        "serial": ["일련번호", "기기 번호"],
        "booking": ["예약 코드", "확인 코드"],
        "phone": ["전화번호", "휴대폰", "연락처", "대표 연락처"],
        "account": [
            "계좌번호",
            "입금 계좌",
            "국민은행",
            "신한은행 계좌",
            "카카오뱅크",
            "통장 번호",
        ],
        "private_ip": ["서버 IP", "접속 주소", "호스트"],
        "commit": ["커밋", "revision"],
        "uuid": ["요청 ID", "UUID"],
        "file_hash": ["파일 해시", "SHA-256"],
        "css_name": ["클래스", "CSS class"],
        "short_base64": ["nonce", "인코딩 값"],
        "mention": ["담당자", "멘션"],
        "package": ["패키지", "설치 버전"],
        "asset": ["그림 파일", "아이콘"],
        "git": ["저장소", "clone 주소"],
        "dotless_host": ["접속 계정", "ssh"],
        "barcode": ["바코드", "상품 코드"],
        "order": ["주문번호", "주문 코드"],
        "invoice": ["송장번호", "등기번호"],
        "date_version": ["기준", "버전"],
        "customer": ["고객번호", "회원번호"],
        "bad_card": ["참조번호"],
        "bad_luhn": ["참조번호"],
        "other_card": ["카드뉴스", "메모리 카드", "scorecard"],
        "service": ["고객센터", "대표번호"],
        "date": ["날짜", "접수일"],
        "version": ["버전", "빌드"],
        "four_part_version": ["버전", "빌드"],
        "short": ["전화번호", "내선"],
        "public": ["서버 IP", "접속 IP"],
        "out_of_range": ["서버 IP", "잘못된 값"],
        "account/bank_shaped": ["문의번호", "상품 코드", "접수 코드", "물류", "반품"],
        "account/amount": ["계좌이체 금액", "입금액"],
        "account/date": ["입금일", "계좌 개설일"],
        "account/approval": ["이체 승인번호", "입금 승인번호"],
        "account/customer": ["계좌 고객번호", "입금 고객번호"],
        "account/transaction": ["이체 거래번호", "입금 거래번호"],
        "account/unnamed_transaction": ["이체 확인", "입금 내역"],
    },
    "test": {
        "secret": ["API key", "시크릿", "인증 토큰", "키 값", "Authorization"],
        "email": ["이메일", "e-mail", "회신 주소", "아이디(이메일)"],
        "rrn": [
            "주민등록번호",
            "주민번호",
            "주민등록 번호",
            "외국인등록번호",
            "본인 확인용 주민번호",
        ],
        "driver_license": ["운전면허 번호", "면허증 번호", "운전면허증"],
        "passport": ["여권 번호", "passport no", "여권번호"],
        "product": ["제품 번호", "SKU"],
        "serial": ["시리얼", "S/N"],
        "booking": ["PNR", "인증 코드"],
        "card": ["카드번호", "카드", "법인카드", "card number", "결제 수단"],
        "phone": ["전화번호", "핸드폰 번호", "연락처", "tel", "회사 전화", "비상 연락망"],
        "account": [
            *("계좌번호", "계좌 번호", "환불받을 계좌", "우리은행", "하나은행 통장", "농협"),
            *("토스뱅크", "기업은행 계좌", "KB국민", "우체국 예금", "송금받을 곳", "새마을금고"),
        ],
        "private_ip": ["내부 IP", "DB 서버", "gateway", "IP 주소"],
        "commit": ["commit", "배포 리비전"],
        "uuid": ["trace id", "작업 ID"],
        "file_hash": ["체크섬", "digest"],
        "css_name": ["className", "스타일 이름"],
        "short_base64": ["IV", "세션 값"],
        "mention": ["작성자", "cc"],
        "package": ["의존성", "npm"],
        "asset": ["이미지", "파일명"],
        "git": ["원격 저장소", "remote"],
        "dotless_host": ["접속 대상", "로그인 계정"],
        "barcode": ["EAN", "바코드 번호"],
        "order": ["주문번호", "주문 번호"],
        "invoice": ["운송장", "송장 번호"],
        "date_version": ["업데이트", "릴리스"],
        "customer": ["고객 번호", "회원 ID"],
        "bad_card": ["관리번호"],
        "bad_luhn": ["관리번호"],
        "other_card": ["카드 게임", "카드지갑", "그래픽카드", "postcard"],
        "service": ["고객센터", "콜센터 번호"],
        "date": ["예약일", "방문 날짜"],
        "version": ["앱 버전", "펌웨어"],
        "four_part_version": ["앱 버전", "펌웨어"],
        "short": ["연락처", "전화"],
        "public": ["외부 IP", "접속 기록"],
        "out_of_range": ["IP 주소", "입력값"],
        "account/bank_shaped": ["접수번호", "예약 번호", "배송 코드", "택배", "수리 접수"],
        "account/amount": ["송금 금액", "이체 한도", "통장 잔액"],
        "account/date": ["송금일", "통장 개설일", "이체 예정일"],
        "account/approval": ["송금 승인번호", "계좌이체 승인번호"],
        "account/customer": ["은행 고객번호", "통장 고객번호", "농협 고객번호"],
        "account/transaction": ["송금 거래번호", "계좌이체 거래번호", "우체국 거래번호"],
        "account/unnamed_transaction": ["송금 완료", "계좌이체 처리 결과"],
    },
}
