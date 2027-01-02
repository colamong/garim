"""전체 텍스트를 한 번에 보는 단순한 비교용 검출기.

규칙을 설계 문서에서 따로 옮겨 적었다. 스캐너와 검출기 코드를 가져다 쓰지 않는다.
"""

import calendar
import ipaddress
import re
import unicodedata
from dataclasses import replace

from garim.model import Finding, Kind, Policy

HYPHENS = "‐‑‒–—―−－"
SPACES = "\u00a0\u2007\u202f\u3000"

ESCAPED_PLUS = "\0" * 5 + "\ue000"  # JSON에서 `\u002B`로 적은 `+`
WORD_START = "(?<![0-9A-Za-z])"
BEFORE = rf"{WORD_START}(?<![0-9][-.])"
AFTER = r"(?![0-9A-Za-z])(?![-.][0-9])"
G = "(?:| |  | ?- ?)"  # 번호의 묶음 사이
WIDE = re.compile("[- ][- ]")  # 다른 값과의 사이일 수 있는 간격
S = rf"(?:\.|{G})"

RRN = re.compile(rf"{BEFORE}(\d\d)(\d\d)(\d\d)({G})([1-8])(\d{{5}})(\d){AFTER}", re.ASCII)
RRN_WORDS = re.compile("(?:주민|주민등록|외국인|외국인등록) ?번호|생년월일")

PHONE_FORMS = [
    ("phone.mobile", "10", r"\d{4}"),
    ("phone.mobile", "1[16789]", r"\d{3,4}"),
    ("phone.landline", "2|3[123]|4[1234]|5[12345]|6[1234]", r"\d{3,4}"),
    ("phone.internet", "70", r"\d{4}"),
    ("phone.personal", r"50\d", r"\d{3,4}"),
]
PHONES = [
    (
        rule,
        re.compile(
            rf"{BEFORE}(?:\(0(?:{area})\)|0(?:{area})\)|0(?:{area})"
            rf"|(?:(?:\+|{ESCAPED_PLUS})82{S}|0082(?:\.|  ?| ?- ?))(?:\(0\){S}|0?)(?:{area}))"
            rf"{S}{exchange}{S}\d{{4}}{AFTER}",
            re.ASCII,
        ),
    )
    for rule, area, exchange in PHONE_FORMS
]

CARD_GROUPS = {
    r"4\d{3}": [(4, 4, 4), (4, 4, 4, 3)],
    r"5[1-5]\d\d": [(4, 4, 4)],
    r"(?:222[1-9]|22[3-9]\d|2[3-6]\d\d|27[01]\d|2720)": [(4, 4, 4)],
    r"3[47]\d\d": [(6, 5)],
    r"(?:30[0-5]\d|3[68]\d\d)": [(6, 4)],
    r"(?:352[89]|35[3-8]\d)": [(4, 4, 4)],
    r"62\d\d": [(4, 4, 4), (4, 4, 4, 1), (4, 4, 4, 2), (4, 4, 4, 3)],
    r"9\d{3}": [(4, 4, 4)],
}
CARDS = [
    re.compile(BEFORE + first + "".join(rf"{G}\d{{{n}}}" for n in rest) + AFTER, re.ASCII)
    for first, groups in CARD_GROUPS.items()
    for rest in groups
]
U = "[0-9A-Za-z_-]"
SECRETS = {
    "secret.aws": r"(?:AKIA|ASIA|ABIA|ACCA)[A-Z2-7]{16}(?![0-9A-Za-z])",
    "secret.github": rf"(?:gh[pousr]_[0-9A-Za-z]{{36}}|github_pat_\w{{30}}){U}*",
    "secret.openai": rf"sk-(?:[0-9A-Za-z]{{20}}|(?:proj|svcacct|admin)-{U}{{20}}){U}*",
    "secret.anthropic": rf"sk-ant-{U}{{20,}}",
    "secret.google": rf"AIza{U}{{35,}}",
    "secret.slack": rf"(?:xox[abeoprs]|xapp-\d)-[0-9A-Za-z-]{{10}}{U}*",
    "secret.jwt": rf"eyJ{U}{{20,}}(?:\.{U}+)*",
}
SECRET_PATTERNS = {rule: re.compile(WORD_START + body, re.ASCII) for rule, body in SECRETS.items()}
EMAIL = re.compile(
    rf"([0-9A-Za-z](?:[0-9A-Za-z._%+-]|{ESCAPED_PLUS})*)"
    r"@([0-9A-Za-z][0-9A-Za-z-]*(?:\.[0-9A-Za-z-]+)+)"
)
ACCOUNT = re.compile(rf"{BEFORE}\d(?:-?\d){{9,13}}{AFTER}", re.ASCII)
ACCOUNT_WORDS = re.compile(
    "계좌|통장|입금|송금|이체|신한|농협|카카오뱅크|토스뱅크|케이뱅크|새마을|신협|우체국|수협"
    "|(?:국민|우리|하나|기업|부산|대구|광주|전북|경남|제주)은행|SC제일|씨티"
)
IPV4 = re.compile(rf"{BEFORE}(?:\d{{1,3}}\.){{3}}\d{{1,3}}{AFTER}", re.ASCII)
OTHER_NUMBER = re.compile("(?:고객|거래|승인|주문|송장) ?번호")
ANY_NUMBER = re.compile("번호|코드|접수|예약|문의|주문|배송|택배|물류|송장|등기|반품")
BANK_GROUPS = re.compile(
    r"\d{3}-\d\d-\d{6}|\d{3,4}-\d{3}-\d{6}|\d{6}-\d\d-\d{6}|\d{4}-\d\d-\d{7}"
    r"|\d{3}-\d{6}-\d{5}|\d{3}-\d{4}-\d{4}-\d\d",
    re.ASCII,
)
SPACED_ACCOUNTS = [
    re.compile(BEFORE + "(?:  ?| ?- ?)".join(rf"\d{{{n}}}" for n in sizes) + AFTER, re.ASCII)
    for sizes in [(3, 2, 6), (3, 3, 6), (4, 3, 6), (6, 2, 6), (3, 6, 5), (3, 4, 4, 2)]
]
LINK = r"번?[은는이가을를도의]? ?\(?"
BANKS_AFTER = "|".join(
    word for word in ACCOUNT_WORDS.pattern.split("|") if word not in ("입금", "송금", "이체")
)
ACCOUNT_AFTER = re.compile(
    rf"{LINK}(?:{BANKS_AFTER})(?!(?<=계좌) ?이체)|번?으?로 ?(?:입금|송금|이체)"
)
CARD_AFTER = re.compile(rf"{LINK}(?:신용|체크|법인)?카드")
OTHER_CARDS = "카드 ?(?:뉴스|게임|놀이|섹션|지갑|리더)"
NOT_CARD_AFTER = re.compile(LINK + OTHER_CARDS)
PASSPORT = re.compile(
    rf"{BEFORE}(?:[A-Z]\d{{8}}|[A-Z]\d{{3}}[A-Z]\d{{4}}|[A-Z]{{2}}\d{{7}}){AFTER}", re.ASCII
)
PASSPORT_AFTER = re.compile(rf"{LINK}(?:여권|(?i:passport))")
LICENSE = re.compile(rf"{BEFORE}(?:1[1-9]|2[0-8]){G}\d\d{G}\d{{6}}{G}\d\d{AFTER}", re.ASCII)
LUHN_DOUBLED = (0, 2, 4, 6, 8, 1, 3, 5, 7, 9)


PRIVATE_NETWORKS = [
    ipaddress.ip_network(block) for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
]


def reference_scan(text: str, policy: Policy) -> tuple[Finding, ...]:
    plain = _plain_text(text)
    candidates = [
        *_secrets(plain),
        *_emails(plain),
        *_rrns(plain, policy),
        *_cards(plain),
        *_phones(plain),
        *_licenses(plain),
        *_passports(plain),
        *_accounts(plain),
        *_ips(plain),
    ]
    order = list(Kind)
    # 계좌는 긴 후보부터 본다. 띄어 쓴 긴 후보는 앞에 단어가 없으면 짧은 후보로 넘어간다.
    candidates.sort(
        key=lambda f: (f.start, order.index(f.kind), -f.end if f.kind is Kind.ACCOUNT else f.end)
    )

    chosen: list[Finding] = []
    for finding in candidates:
        if finding.kind is Kind.ACCOUNT:
            finding = _judge_account(plain, finding, chosen)
            if finding is None:
                continue
        if finding.kind not in policy.kinds or finding.score < policy.thresholds[finding.kind]:
            continue
        if not chosen or finding.start >= chosen[-1].end:
            chosen.append(finding)
    return tuple(chosen)


def _plain_text(text: str) -> str:
    """JSON 이스케이프를 이루는 글자를 지우되 뜻이 있는 글자 하나는 끝자리에 남긴다."""
    plain, pos = "", 0
    while pos < len(text):
        if text[pos] != "\\":
            plain += _plain(text[pos])
            pos += 1
            continue
        letter = text[pos + 1 : pos + 2]
        if letter == "u":
            hexes = re.match("[0-9A-Fa-f]{0,4}", text[pos + 2 :]).group()
            meaning = {"002b": ESCAPED_PLUS, "002f": "\0" * 5 + "/", "003d": "\0" * 5 + "="}
            plain += meaning.get(hexes.lower(), "\0" * (2 + len(hexes)))
        elif letter and letter in '"\\/bfnrt':
            meaning = {"n": "\n", "r": "\r", "t": "\t", "b": "\0", "f": "\0"}
            plain += "\0" + meaning.get(letter, letter)
        else:
            plain += "\0"
        pos = len(plain)
    return plain


def _plain(ch: str) -> str:
    if ch in HYPHENS:
        return "-"
    if ch in SPACES:
        return " "
    if "FULLWIDTH" in unicodedata.name(ch, "") and unicodedata.normalize("NFKC", ch).isalnum():
        return unicodedata.normalize("NFKC", ch)
    return ch


def _matches(pattern: re.Pattern[str], text: str):
    """겹치는 것까지 모든 시작 위치에서 찾는다."""
    return filter(None, (pattern.match(text, start) for start in range(len(text))))


def _rrns(text: str, policy: Policy):
    for m in _matches(RRN, text):
        named = RRN_WORDS.search(text[max(0, m.start() - 32) : m.start()])
        if len(m.group(4)) > 1 and not named:
            continue
        yy, month, day, separator, gender, _, check = m.groups()
        year = int(yy) + (1900 if int(gender) in (1, 2, 5, 6) else 2000)
        month, day = int(month), int(day)
        if not 1 <= month <= 12 or not 1 <= day <= calendar.monthrange(year, month)[1]:
            continue
        numbers = [int(ch) for ch in m.group() if ch.isdigit()]
        weighted = sum(n * (i % 8 + 2) for i, n in enumerate(numbers[:12]))
        expected = (11 - weighted % 11) % 10
        if int(gender) >= 5:
            expected = (expected + 2) % 10

        score = 40
        score += 20 if len(separator) == 1 else 0
        score += 30 if named else 0
        if int(check) == expected:
            score += 20
        elif (year, month, day) < policy.rrn_reform_date.timetuple()[:3]:
            score -= 10
        yield Finding(Kind.RRN, m.start(), m.end(), min(score, 100), "rrn")


def _phones(text: str):
    for rule, pattern in PHONES:
        for m in _matches(pattern, text):
            separated = re.search("[-. ()]", m.group()) and not WIDE.search(m.group())
            yield Finding(Kind.PHONE, m.start(), m.end(), 80 if separated else 60, rule)


def _cards(text: str):
    """같은 자리에서 시작하는 후보를 모아 하나로 정한다."""
    by_start: dict[int, list[str]] = {}
    for pattern in CARDS:
        for m in _matches(pattern, text):
            by_start.setdefault(m.start(), []).append(m.group())
    for start, values in by_start.items():
        left = text[max(0, start - 32) : start]
        shortest = min(values, key=len)
        values = [v for v in values if not WIDE.search(v[len(shortest) :])]
        valid = [value for value in values if _luhn(value)]
        grouped = [v for v in values if all(len(part) <= 6 for part in re.split("[- ]+", v))]
        if valid:
            value = max([min(valid, key=len), *grouped], key=len)
            separated = re.search("[- ]", value) and not WIDE.search(value)
            supported = separated or _names_card(left)
            yield Finding(Kind.CARD, start, start + len(value), 80 if supported else 60, "card")
        elif grouped:
            value = max(grouped, key=len)
            # 다른 번호 이름을 지우고 남은 오른쪽에 카드라는 말이 있어야 한다.
            *_, nearest = OTHER_NUMBER.split(left)
            named = _names_card(nearest)
            if not named and nearest == left:
                after = text[start + len(value) :]
                named = CARD_AFTER.match(after) and not NOT_CARD_AFTER.match(after)
            if named:
                yield Finding(Kind.CARD, start, start + len(value), 60, "card")


def _luhn(value: str) -> bool:
    numbers = [int(ch) for ch in value if ch.isdigit()]
    return (sum(numbers[-1::-2]) + sum(LUHN_DOUBLED[n] for n in numbers[-2::-2])) % 10 == 0


def _names_card(left: str) -> bool:
    """다른 뜻의 말을 지우고 남은 글에 카드라는 말이 있다."""
    if "카드" in re.sub(rf"(메모리|그래픽|포스트) ?카드|{OTHER_CARDS}", "", left):
        return True
    kinds, ends = ("", "credit", "debit", "check", "bank"), ("", "s", "no", "num", "number")
    names = {f"{kind}card{end}" for kind in kinds for end in ends}
    return any(word in names for word in re.findall("[a-z]+", left.lower()))


def _licenses(text: str):
    for m in _matches(LICENSE, text):
        named = "면허" in text[max(0, m.start() - 32) : m.start()]
        separated = len(re.findall("[- ]", m.group())) == 3 and not WIDE.search(m.group())
        score = 80 if named else 60 if separated else 40
        yield Finding(Kind.DRIVER_LICENSE, m.start(), m.end(), score, "driver_license")


def _passports(text: str):
    for m in _matches(PASSPORT, text):
        left = text[max(0, m.start() - 32) : m.start()]
        named = re.search("여권|passport", left, re.IGNORECASE)
        named = named or PASSPORT_AFTER.match(text, m.end())
        korean = re.fullmatch(r"[MSRGD]\d+[A-Z]\d+", m.group())
        score = 80 if named else 60 if korean else 40
        yield Finding(Kind.PASSPORT, m.start(), m.end(), score, "passport")


def _accounts(text: str):
    """점수는 단어가 있을 때의 값이다. 단어가 없으면 고를 때 낮춘다."""
    plain_ends = {m.start(): m.end() for m in _matches(ACCOUNT, text)}
    for pattern in [ACCOUNT, *SPACED_ACCOUNTS]:
        for m in _matches(pattern, text):
            if m.start() in plain_ends and WIDE.search(text[plain_ends[m.start()] : m.end()]):
                continue
            separated = not m.group().isdigit() and not WIDE.search(m.group())
            yield Finding(Kind.ACCOUNT, m.start(), m.end(), 70 if separated else 60, "account")


def _judge_account(text: str, finding: Finding, chosen: list[Finding]) -> Finding | None:
    start, end = finding.start, finding.end
    if OTHER_NUMBER.search(text[max(0, start - 10) : start]):
        return None
    on_left = _has_account_on_left(text, finding, chosen)
    if " " in text[start:end]:
        # 띄어 쓴 번호는 계좌나 은행 이름, 직전 계좌 뒤에 돈을 옮긴다는 말이 없어야 한다.
        last = max(text.rfind(word, max(0, start - 32), start) for word in ("입금", "송금", "이체"))
        names = [
            max(0, start - 32) + m.start()
            for m in ACCOUNT_WORDS.finditer(text[max(0, start - 32) : start])
            if m.group() not in ("입금", "송금", "이체")
        ]
        if chosen and chosen[-1].kind is Kind.ACCOUNT and start - chosen[-1].end <= 32:
            names.append(chosen[-1].end)
        return finding if on_left and max(names, default=-1) > last else None
    if on_left:
        return finding
    if OTHER_NUMBER.search(text[max(0, start - 32) : start]):
        return None
    if ACCOUNT_AFTER.match(text, end):
        return finding
    if ANY_NUMBER.search(text[max(0, start - 10) : start]):
        return None
    return replace(finding, score=50) if BANK_GROUPS.fullmatch(text, start, end) else None


def _has_account_on_left(text: str, finding: Finding, chosen: list[Finding]) -> bool:
    start = finding.start
    # 마지막으로 나온 다른 번호 이름 뒤에 계좌 단어나 직전 계좌가 있어야 한다.
    left = max(0, start - 32)
    names = [m.start() for m in OTHER_NUMBER.finditer(text[left:start])]
    after_name = left + (names[-1] if names else 0)
    if ACCOUNT_WORDS.search(text[after_name:start]):
        return True
    if not chosen or chosen[-1].kind is not Kind.ACCOUNT:
        return False
    return start - chosen[-1].end <= 32 and (not names or chosen[-1].end > after_name)


def _ips(text: str):
    for m in _matches(IPV4, text):
        try:
            address = ipaddress.ip_address(m.group())
        except ValueError:
            continue
        if any(address in network for network in PRIVATE_NETWORKS):
            yield Finding(Kind.PRIVATE_IP, m.start(), m.end(), 80, "private_ip")


def _secrets(text: str):
    for rule, pattern in SECRET_PATTERNS.items():
        for m in _matches(pattern, text):
            yield Finding(Kind.SECRET, m.start(), m.end(), 90, rule)


def _emails(text: str):
    for m in _matches(EMAIL, text):
        local, domain = m.groups()
        # `git@`은 저장소 주소다. 아이디 중간에서 시작한 경우도 전체 아이디로 본다.
        whole = re.search(r"[0-9A-Za-z._%+-]*\Z", text[: m.start()]).group() + local
        version = re.match(r"v?\d+\.\d+\.\d", domain)
        image = re.match(r"\d(\.\d)?x\.(pn|jp|we|gi|sv)", domain)
        if version or image:
            continue
        if re.search(r"\.[A-Za-z]{2}", domain) and whole.lstrip("._%+-") != "git":
            yield Finding(Kind.EMAIL, m.start(), m.end(), 80, "email")


def has_long_email(text: str) -> bool:
    """창 하나를 넘는 이메일. 앞 글자가 남을 수 있어 비교에서 뺀다(설계 5.2절)."""
    plain = _plain_text(text)
    # `a@b.com+c@d`처럼 겹친 주소도 센다.
    local = rf"(?:[0-9A-Za-z._%+-]|{ESCAPED_PLUS})"
    starts = rf"(?<![0-9A-Za-z._%+\-{ESCAPED_PLUS[-1]}])"
    addresses = re.findall(rf"{starts}(?=({local}++@[0-9A-Za-z.-]*))", plain)
    return any(len(address) >= 64 for address in addresses)


def has_private_key(text: str) -> bool:
    """개인 키의 끝은 줄 모양을 차례로 보고 정한다. `test_private_key.py`에서 따로 확인한다."""
    return "PRIVATE KEY-----" in _plain_text(text)
