import pytest

from bench.generate import Gold, Sample
from bench.score import score, wilson
from garim import Finding, Kind


def finding(kind, start, end):
    return Finding(kind, start, end, 80, "x")


def phone_sample(group="phone/gold/all"):
    return Sample("가 010-0000-0000 나", (Gold(Kind.PHONE, 2, 15),), group)


def phone(report):
    return report.kinds[Kind.PHONE]


def test_wilson_interval():
    low, high = wilson(291, 300)

    assert round(low, 3) == 0.944
    assert round(high, 3) == 0.984
    assert wilson(0, 0) == (0.0, 1.0)
    assert wilson(300, 300)[1] == 1.0


def test_exact_match():
    result = phone(score([phone_sample()], [(finding(Kind.PHONE, 2, 15),)]))

    assert (result.recall.success, result.recall.total) == (1, 1)
    assert (result.precision.success, result.precision.total) == (1, 1)
    assert result.extra_characters == 0


@pytest.mark.parametrize(("start", "end"), [(3, 15), (2, 14), (5, 9)])
def test_partial_masking_fails_recall_but_counts_for_precision(start, end):
    result = phone(score([phone_sample()], [(finding(Kind.PHONE, start, end),)]))

    assert result.recall.success == 0
    assert result.precision.success == 1


def test_extra_masked_characters_are_counted():
    result = phone(score([phone_sample()], [(finding(Kind.PHONE, 1, 17),)]))

    assert result.recall.success == 1
    assert result.precision.success == 1
    assert result.extra_characters == 3


def test_gold_covered_by_two_findings_is_recalled():
    findings = (finding(Kind.PHONE, 2, 8), finding(Kind.ACCOUNT, 8, 15))

    assert phone(score([phone_sample()], [findings])).recall.success == 1


def test_wrong_kind_hurts_the_precision_of_the_predicted_kind():
    report = score([phone_sample()], [(finding(Kind.ACCOUNT, 2, 15),)])

    assert phone(report).recall.success == 1
    assert phone(report).precision.total == 0
    account = report.kinds[Kind.ACCOUNT]
    assert (account.precision.success, account.precision.total) == (0, 1)


def test_false_positive_is_counted_in_its_group():
    sample = Sample("1588-0000", (), "phone/fake/service")

    report = score([sample, sample], [(finding(Kind.PHONE, 0, 9),), ()])

    assert (phone(report).precision.success, phone(report).precision.total) == (0, 1)
    fake = report.groups["phone/fake/service"]
    assert (fake.success, fake.total) == (1, 2)


def test_groups_report_recall_for_gold_and_masked_share_for_fakes():
    samples = [phone_sample(), phone_sample("phone/gold/other")]

    groups = score(samples, [(finding(Kind.PHONE, 2, 15),), ()]).groups

    assert (groups["phone/gold/all"].success, groups["phone/gold/all"].total) == (1, 1)
    assert (groups["phone/gold/other"].success, groups["phone/gold/other"].total) == (0, 1)


def test_sample_and_prediction_counts_must_match():
    with pytest.raises(ValueError):
        score([phone_sample()], [])


def test_rate_value():
    recall = phone(score([phone_sample()] * 2, [(finding(Kind.PHONE, 2, 15),), ()])).recall

    assert recall.value == 0.5
    assert recall.interval == wilson(1, 2)
