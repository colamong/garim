import ipaddress
import json
import re
from collections import Counter
from datetime import date

import pytest

from bench.generate import (
    DATASET_PATH,
    REFORM_DATE,
    SEEDS,
    Templates,
    digest,
    generate,
    load_templates,
)
from garim import Kind

SPLITS = ("tune", "test")
SAMPLES = {split: list(generate(split, SEEDS[split])) for split in SPLITS}


def groups(split, prefix):
    counts = Counter(sample.group for sample in SAMPLES[split])
    return {
        group.removeprefix(prefix): n for group, n in counts.items() if group.startswith(prefix)
    }


def gold_values(split, prefix):
    for sample in SAMPLES[split]:
        if sample.group.startswith(prefix):
            (gold,) = sample.gold
            yield sample, sample.text[gold.start : gold.end]


def digits_of(text):
    return re.sub(r"\D", "", text)


def test_enough_templates_and_none_shared():
    tune, test = load_templates("tune"), load_templates("test")

    assert sum(map(len, tune)) >= 15
    assert sum(map(len, test)) >= 30
    squeezed = [{re.sub(r"\s", "", t) for group in split for t in group} for split in (tune, test)]
    assert squeezed[0].isdisjoint(squeezed[1])
    assert isinstance(tune, Templates)


@pytest.mark.parametrize("split", SPLITS)
def test_templates_do_not_name_any_kind(split):
    """틀에 항목 이름이 있으면 묶음 구성이 섞인다. 이름은 이름표 자리에서만 온다."""
    names = "주민|외국인|생년|계좌|통장|입금|송금|이체|은행|카드|card|전화|번호|메일|키|주소"
    names += "|여권|passport|면허"
    for group in load_templates(split):
        for template in group:
            assert template.count("{value}") == 1
            assert not re.search(names, template, re.IGNORECASE), template


@pytest.mark.parametrize("split", SPLITS)
def test_300_gold_and_300_fake_for_each_kind(split):
    for kind in Kind:
        assert sum(groups(split, f"{kind.value}/gold/").values()) == 300
        assert sum(groups(split, f"{kind.value}/fake/").values()) == 300
    assert len(SAMPLES[split]) == 600 * len(Kind)


@pytest.mark.parametrize("split", SPLITS)
def test_gold_exists_only_in_gold_groups(split):
    for sample in SAMPLES[split]:
        kind, label, _ = sample.group.split("/")
        assert [gold.kind.value for gold in sample.gold] == ([kind] if label == "gold" else [])


@pytest.mark.parametrize("split", SPLITS)
def test_group_sizes(split):
    assert groups(split, "rrn/gold/") == {"separator": 210, "word": 60, "bare": 30}
    assert groups(split, "account/gold/") == {"before": 270, "after": 30}
    assert groups(split, "card/gold/") == {"all": 270, "mistyped": 30}
    assert groups(split, "driver_license/gold/") == {"separator": 270, "word": 30}
    assert groups(split, "passport/gold/") == {"before": 240, "after": 30, "bare": 30}
    assert groups(split, "account/fake/") == {
        **dict.fromkeys(["date", "approval", "customer", "transaction"], 57),
        **{"amount": 42, "bank_shaped": 15, "unnamed_transaction": 15},
    }
    assert groups(split, "card/fake/") == {
        **{"bad_luhn": 100, "order": 100, "invoice": 70, "other_card": 30},
    }
    expected = {
        "secret": ["commit", "uuid", "file_hash", "css_name", "short_base64"],
        "email": ["mention", "package", "asset", "git", "dotless_host"],
        "rrn": ["barcode", "order", "invoice", "date_version", "customer", "bad_card"],
        "phone": ["service", "date", "version", "short"],
        "driver_license": ["order", "invoice", "date_version"],
        "passport": ["product", "serial", "booking"],
        "private_ip": ["public", "out_of_range", "version", "four_part_version"],
    }
    for kind, names in expected.items():
        assert groups(split, f"{kind}/fake/") == dict.fromkeys(names, 300 // len(names))


@pytest.mark.parametrize("split", SPLITS)
def test_same_seed_gives_the_same_data(split):
    seed = SEEDS[split]

    assert digest(generate(split, seed)) == digest(SAMPLES[split])
    assert digest(generate(split, seed + 1)) != digest(SAMPLES[split])


def test_recorded_hash_matches():
    recorded = json.loads(DATASET_PATH.read_text())

    for split in SPLITS:
        assert recorded[split]["seed"] == SEEDS[split]
        assert recorded[split]["samples"] == len(SAMPLES[split])
        assert recorded[split]["sha256"] == digest(SAMPLES[split])


@pytest.mark.parametrize("split", SPLITS)
def test_registration_numbers_are_from_the_2090s(split):
    births = Counter()
    for sample, value in gold_values(split, "rrn/gold/"):
        number = digits_of(value)
        assert len(number) == 13
        assert number[6] in "3478"
        birth = date(2000 + int(number[:2]), int(number[2:4]), int(number[4:6]))
        assert birth.year in range(2090, 2100)
        after = birth >= REFORM_DATE
        births[sample.group, after] += 1
        assert (len(value) == 14) == sample.group.endswith("separator")
        if not after:
            weights = [2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5]
            total = sum(int(d) * w for d, w in zip(number, weights, strict=False))
            offset = 2 if number[6] in "78" else 0
            assert (11 - total % 11 + offset) % 10 == int(number[12])

    assert births["rrn/gold/separator", True] == 42
    assert births["rrn/gold/word", True] == 12
    assert births["rrn/gold/bare", True] == 6


@pytest.mark.parametrize("split", SPLITS)
def test_other_gold_values_are_synthetic_and_well_formed(split):
    for _, value in gold_values(split, "email/gold/"):
        host = value.partition("@")[2]
        assert host.endswith(".invalid") or re.fullmatch(r"([a-z0-9-]+\.)*example\.com", host)
    for _, value in gold_values(split, "phone/gold/"):
        digits = digits_of(value.replace("+82", "0"))
        area = re.match(r"02|050\d|0\d\d", digits).group()
        assert digits[len(area)] == "0", "가입자 국번이 0으로 시작하는 번호는 쓰이지 않는다"
    for _, value in gold_values(split, "card/gold/all"):
        numbers = [int(ch) for ch in digits_of(value)]
        doubled = sum(n * 2 - 9 * (n > 4) for n in numbers[-2::-2])
        assert (sum(numbers[-1::-2]) + doubled) % 10 == 0
    for _, value in gold_values(split, "private_ip/gold/"):
        assert ipaddress.ip_address(value).is_private
    for _, value in gold_values(split, "account/gold/"):
        assert 10 <= len(digits_of(value)) <= 14


@pytest.mark.parametrize("split", SPLITS)
def test_account_word_side(split):
    words = re.compile("계좌|통장|입금|송금|이체|은행|뱅크|농협|신한|KB|토스|우체국|새마을")
    for sample in SAMPLES[split]:
        if sample.group.startswith("account/gold/"):
            (gold,) = sample.gold
            before, after = sample.text[: gold.start], sample.text[gold.end :]
            if sample.group.endswith("before"):
                assert words.search(before)
            else:
                assert not words.search(before)
                assert words.search(after)


@pytest.mark.parametrize("split", SPLITS)
def test_fakes_are_really_fake(split):
    for sample in SAMPLES[split]:
        if sample.group == "private_ip/fake/public":
            (address,) = re.findall(r"\d+\.\d+\.\d+\.\d+", sample.text)
            assert ipaddress.ip_address(address).is_global
        if sample.group in ("card/fake/bad_luhn", "rrn/fake/bad_card"):
            (number,) = re.findall(r"\d[\d -]{12,}\d", sample.text)
            numbers = [int(ch) for ch in digits_of(number)]
            doubled = sum(n * 2 - 9 * (n > 4) for n in numbers[-2::-2])
            assert (sum(numbers[-1::-2]) + doubled) % 10 != 0


def test_fakes_include_the_shapes_the_detectors_could_confuse():
    """점 뒤가 글자로 끝나는 패키지 버전, 배율이 붙은 그림 파일, 네 자리 버전."""
    texts = {
        name: "\n".join(s.text for split in SPLITS for s in SAMPLES[split] if s.group == name)
        for name in ("email/fake/package", "email/fake/asset", "private_ip/fake/four_part_version")
    }

    assert re.search(r"@\d+\.\d+\.\d+-\w+\.[a-z]{2}", texts["email/fake/package"])
    assert re.search(r"@[23]x\.png", texts["email/fake/asset"])
    versions = re.findall(r"\d+\.\d+\.\d+\.\d+", texts["private_ip/fake/four_part_version"])
    assert len(versions) == 150
