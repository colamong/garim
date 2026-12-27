from bench.accuracy import summarize
from bench.score import KindResult, Rate, Report
from garim import Kind


def report(precision, recall, account_before=(270, 270)):
    result = KindResult(Rate(*recall), Rate(*precision), 0)
    groups = {
        "account/gold/before": Rate(*account_before),
        "passport/gold/before": result.recall,
        "account/gold/after": Rate(0, 30),
    }
    return Report(dict.fromkeys(Kind, result), groups)


def passes(summary):
    return {name: kind["pass"] for name, kind in summary["kinds"].items()}


def test_measured_values_at_the_target_pass():
    result = passes(summarize(report(precision=(98, 100), recall=(97, 100))))

    assert result == dict.fromkeys([kind.value for kind in Kind], True)


def test_values_below_the_target_fail():
    low_precision = passes(summarize(report(precision=(979, 1000), recall=(1, 1))))
    low_recall = passes(summarize(report(precision=(1, 1), recall=(969, 1000))))

    for result in (low_precision, low_recall):
        assert result.pop("account") is True
        assert not any(result.values())


def test_account_is_judged_on_words_before_the_number():
    failing = summarize(report((1, 1), recall=(1, 1), account_before=(84, 100)))
    passing = summarize(report((1, 1), recall=(1, 2), account_before=(85, 100)))

    assert passes(failing)["account"] is False
    assert passes(passing)["account"] is True
    assert passing["kinds"]["account"]["recall"]["value"] == 0.5
    assert passing["kinds"]["account"]["judged_recall"]["value"] == 0.85


def test_rates_carry_counts_and_intervals():
    rrn = summarize(report((291, 300), (300, 300)))["kinds"]["rrn"]["precision"]

    assert rrn == {"success": 291, "total": 300, "value": 0.97, "ci95": [0.944, 0.984]}
