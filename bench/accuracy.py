"""항목별 정밀도와 재현율을 재고 설계 10절 기준과 견준다."""

import json
from pathlib import Path

from bench.generate import REFORM_DATE, SEEDS, Split, digest, generate
from bench.score import Rate, Report, score
from garim import Kind, Policy, scan

RESULT_PATH = Path(__file__).parent / "results" / "accuracy.json"

DEFAULT_TARGET = (0.98, 0.97)  # 정밀도, 재현율
TARGETS = {Kind.ACCOUNT: (0.90, 0.85)}
# 옆의 단어로 판정하는 항목의 재현율은 단어가 번호 앞에 온 경우로만 판정한다.
JUDGED_GROUPS = {Kind.ACCOUNT: "account/gold/before", Kind.PASSPORT: "passport/gold/before"}

POLICY = Policy(rrn_reform_date=REFORM_DATE)


def run(split: Split) -> dict[str, object]:
    """측정 결과를 돌려준다. 시험용 결과만 파일로 남긴다."""
    samples = list(generate(split, SEEDS[split]))
    report = score(samples, (scan(sample.text, POLICY) for sample in samples))
    result = {"split": split, "dataset_sha256": digest(samples), **summarize(report)}
    if split == "test":
        RESULT_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result


def summarize(report: Report) -> dict[str, dict[str, object]]:
    kinds = {}
    for kind, result in report.kinds.items():
        precision_target, recall_target = TARGETS.get(kind, DEFAULT_TARGET)
        group = JUDGED_GROUPS.get(kind)
        judged = result.recall if group is None else report.groups[group]
        kinds[kind.value] = {
            "precision": _rate(result.precision),
            "recall": _rate(result.recall),
            "judged_recall": _rate(judged),
            "extra_characters": result.extra_characters,
            "target": {"precision": precision_target, "recall": recall_target},
            "pass": result.precision.value >= precision_target and judged.value >= recall_target,
        }
    groups = {name: _rate(rate) for name, rate in report.groups.items()}
    return {"kinds": kinds, "groups": groups}


def _rate(rate: Rate) -> dict[str, object]:
    return {
        "success": rate.success,
        "total": rate.total,
        "value": round(rate.value, 4),
        "ci95": [round(bound, 3) for bound in rate.interval],
    }
