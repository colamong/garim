"""정답과 검출 결과를 견준다(설계 9.1절).

- 재현율: 정답의 모든 글자가 가려져야 성공이다. 어느 항목으로 가렸는지는 묻지 않는다.
- 정밀도: 검출한 구간이 같은 항목의 정답과 겹치면 맞음이다. 다른 항목의 문장에서 나온
  검출도 센다.
"""

import math
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from bench.generate import Sample
from garim import Finding, Kind

Z_95 = 1.959964


@dataclass(frozen=True, slots=True)
class Rate:
    success: int
    total: int

    @property
    def value(self) -> float:
        return self.success / self.total if self.total else 0.0

    @property
    def interval(self) -> tuple[float, float]:
        return wilson(self.success, self.total)


@dataclass(frozen=True, slots=True)
class KindResult:
    recall: Rate
    precision: Rate
    extra_characters: int  # 맞은 검출이 정답 밖까지 가린 글자 수


@dataclass(frozen=True, slots=True)
class Report:
    kinds: dict[Kind, KindResult]
    groups: dict[str, Rate]  # 정답 묶음은 재현율, 가짜 묶음은 잘못 가린 비율


def wilson(success: int, total: int) -> tuple[float, float]:
    """비율의 95% 신뢰구간(Wilson)."""
    if total == 0:
        return 0.0, 1.0
    rate = success / total
    z2 = Z_95**2
    center = rate + z2 / (2 * total)
    margin = Z_95 * math.sqrt(rate * (1 - rate) / total + z2 / (4 * total**2))
    scale = 1 + z2 / total
    return max(0.0, (center - margin) / scale), min(1.0, (center + margin) / scale)


def score(samples: Iterable[Sample], predictions: Iterable[tuple[Finding, ...]]) -> Report:
    gold_total, recalled = Counter(), Counter()
    predicted, correct, extra = Counter(), Counter(), Counter()
    group_total, group_success = Counter(), Counter()

    for sample, findings in zip(samples, predictions, strict=True):
        masked = {position for f in findings for position in range(f.start, f.end)}
        covered = [masked.issuperset(range(gold.start, gold.end)) for gold in sample.gold]
        for gold, is_covered in zip(sample.gold, covered, strict=True):
            gold_total[gold.kind] += 1
            recalled[gold.kind] += is_covered
        for found in findings:
            overlap = sum(
                max(0, min(found.end, gold.end) - max(found.start, gold.start))
                for gold in sample.gold
                if gold.kind is found.kind
            )
            predicted[found.kind] += 1
            correct[found.kind] += overlap > 0
            if overlap:
                extra[found.kind] += found.end - found.start - overlap
        group_total[sample.group] += 1
        group_success[sample.group] += all(covered) if sample.gold else bool(findings)

    return Report(
        kinds={
            kind: KindResult(
                recall=Rate(recalled[kind], gold_total[kind]),
                precision=Rate(correct[kind], predicted[kind]),
                extra_characters=extra[kind],
            )
            for kind in Kind
        },
        groups={group: Rate(group_success[group], total) for group, total in group_total.items()},
    )
