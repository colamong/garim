"""스캐너와 비교용 검출기의 결과가 같다(설계 9.3절)."""

from collections import Counter
from random import Random

from garim import scan
from tests.reference import has_long_email, has_private_key, reference_scan
from tests.test_invariance import EXAMPLES, POLICIES
from tests.texts import random_text

TEXTS = 14_000


def test_scanner_agrees_with_reference():
    rng = Random(8)
    rules = Counter()
    skipped = private_keys = 0
    for text in [*EXAMPLES, *(random_text(rng) for _ in range(TEXTS))]:
        if has_long_email(text):
            skipped += 1
            continue
        if has_private_key(text):
            private_keys += 1
            continue
        policy = rng.choice(POLICIES)
        findings = scan(text, policy)
        assert findings == reference_scan(text, policy), repr(text)
        rules.update((finding.rule, finding.score) for finding in findings)

    print(sorted(rules.items()))
    print(f"skipped={skipped} private_keys={private_keys}")
    assert skipped < TEXTS * 0.1
    assert private_keys < TEXTS * 0.4
    # 규칙마다 실제로 비교가 일어났는지 본다.
    assert {score for rule, score in rules if rule == "rrn"} == set(range(30, 101, 10))
    for name in ("mobile", "landline", "internet", "personal"):
        assert {rules[f"phone.{name}", score] > 0 for score in (60, 80)} == {True}
    assert {score for rule, score in rules if rule == "card"} == {60, 80}
    assert {score for rule, score in rules if rule == "account"} == {50, 60, 70}
    assert {score for rule, score in rules if rule == "driver_license"} == {40, 60, 80}
    assert {score for rule, score in rules if rule == "passport"} == {40, 60, 80}
    assert rules["private_ip", 80] > 0
    for name in ("aws", "github", "openai", "anthropic", "google", "slack", "jwt"):
        assert rules[f"secret.{name}", 90] > 0
    assert rules["email", 80] > 0
