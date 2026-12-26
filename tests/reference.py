"""전체 텍스트를 한 번에 보는 단순한 비교용 검출기.

규칙을 설계 문서에서 따로 옮겨 적었다. 스캐너와 검출기 코드를 가져다 쓰지 않는다.
"""

import calendar
import ipaddress
import re
import unicodedata

from garim.model import Finding, Kind, Policy

HYPHENS = "‐‑‒–—―−－"
SPACES = "\u00a0\u2007\u202f\u3000"

BEFORE = r"(?<![0-9A-Za-z])(?<![0-9][-.])"
AFTER = r"(?![0-9A-Za-z])(?![-.][0-9])"
S = "[-. ]?"

RRN = re.compile(rf"{BEFORE}(\d\d)(\d\d)(\d\d)([- ]?)([1-8])(\d{{5}})(\d){AFTER}", re.ASCII)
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
            rf"{BEFORE}(?:\(0(?:{area})\)|0(?:{area})\)|0(?:{area})|\+82{S}(?:{area}))"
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
    re.compile(BEFORE + first + "".join(rf"[- ]?\d{{{n}}}" for n in rest) + AFTER, re.ASCII)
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
SECRET_PATTERNS = {
    rule: re.compile("(?<![0-9A-Za-z])" + body, re.ASCII) for rule, body in SECRETS.items()
}
EMAIL = re.compile(r"([0-9A-Za-z][0-9A-Za-z._%+-]*)@([0-9A-Za-z][0-9A-Za-z-]*(?:\.[0-9A-Za-z-]+)+)")
ACCOUNT = re.compile(rf"{BEFORE}\d(?:-?\d){{9,13}}{AFTER}", re.ASCII)
ACCOUNT_WORDS = re.compile(
    "계좌|통장|입금|송금|이체|신한|농협|카카오뱅크|토스뱅크|케이뱅크|새마을|신협|우체국|수협"
    "|(?:국민|우리|하나|기업|부산|대구|광주|전북|경남|제주)은행|SC제일|씨티"
)
IPV4 = re.compile(rf"{BEFORE}(?:\d{{1,3}}\.){{3}}\d{{1,3}}{AFTER}", re.ASCII)
OTHER_NUMBER = re.compile("(?:고객|거래|승인|주문|송장)번호")
LUHN_DOUBLED = (0, 2, 4, 6, 8, 1, 3, 5, 7, 9)


PRIVATE_NETWORKS = [
    ipaddress.ip_network(block) for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
]


def reference_scan(text: str, policy: Policy) -> tuple[Finding, ...]:
    plain = "".join(map(_plain, text))
    candidates = [
        *_secrets(plain),
        *_emails(plain),
        *_rrns(plain, policy),
        *_cards(plain),
        *_phones(plain),
        *_accounts(plain),
        *_ips(plain),
    ]
    order = list(Kind)
    candidates.sort(key=lambda f: (f.start, order.index(f.kind), f.end))

    chosen: list[Finding] = []
    for finding in candidates:
        if finding.kind is Kind.ACCOUNT and not _looks_like_account(plain, finding, chosen):
            continue
        if finding.kind not in policy.kinds or finding.score < policy.thresholds[finding.kind]:
            continue
        if not chosen or finding.start >= chosen[-1].end:
            chosen.append(finding)
    return tuple(chosen)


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
        score += 20 if separator else 0
        score += 30 if RRN_WORDS.search(text[max(0, m.start() - 32) : m.start()]) else 0
        if int(check) == expected:
            score += 20
        elif (year, month, day) < policy.rrn_reform_date.timetuple()[:3]:
            score -= 10
        yield Finding(Kind.RRN, m.start(), m.end(), min(score, 100), "rrn")


def _phones(text: str):
    for rule, pattern in PHONES:
        for m in _matches(pattern, text):
            separated = re.search("[-. ()]", m.group())
            yield Finding(Kind.PHONE, m.start(), m.end(), 80 if separated else 60, rule)


def _cards(text: str):
    for pattern in CARDS:
        for m in _matches(pattern, text):
            numbers = [int(ch) for ch in m.group() if ch.isdigit()]
            total = sum(numbers[-1::-2]) + sum(LUHN_DOUBLED[n] for n in numbers[-2::-2])
            if total % 10:
                continue
            separated = len(numbers) < len(m.group())
            worded = re.search("카드|card", text[max(0, m.start() - 32) : m.start()], re.IGNORECASE)
            yield Finding(Kind.CARD, m.start(), m.end(), 80 if separated or worded else 60, "card")


def _accounts(text: str):
    for m in _matches(ACCOUNT, text):
        yield Finding(Kind.ACCOUNT, m.start(), m.end(), 70 if "-" in m.group() else 60, "account")


def _looks_like_account(text: str, finding: Finding, chosen: list[Finding]) -> bool:
    start = finding.start
    if OTHER_NUMBER.search(text[max(0, start - 10) : start]):
        return False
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
    plain = "".join(map(_plain, text))
    addresses = re.findall(r"[0-9A-Za-z._%+-]+@[0-9A-Za-z.-]*", plain)
    return any(len(address) >= 64 for address in addresses)
