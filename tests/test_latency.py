from random import Random

import pytest

from bench.latency import INPUT_BYTES, percentile, typical_inputs, worst_inputs
from garim import scan


def test_typical_inputs_follow_the_design():
    """설계 9.4절: 1,024바이트, 70%는 검출 없음, 30%는 1~3개 포함."""
    texts = typical_inputs(Random(1), 200)

    counts = [len(scan(text)) for text in texts]

    assert {len(text.encode()) for text in texts} == {INPUT_BYTES}
    assert counts.count(0) == 140
    assert {count for count in counts if count} == {1, 2, 3}


def test_worst_inputs_have_the_same_size():
    for texts in worst_inputs(Random(1), 5).values():
        assert {len(text.encode()) for text in texts} == {INPUT_BYTES}


@pytest.mark.parametrize(("percent", "expected"), [(50, 50), (99, 99), (100, 100)])
def test_percentile_is_nearest_rank(percent, expected):
    values = list(range(1, 101))
    Random(1).shuffle(values)

    assert percentile(values, percent) == expected
