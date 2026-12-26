"""4자 조각을 넣을 때마다 붙잡은 글자 수를 잰다(설계 9.4절)."""

import json
from collections.abc import Iterable
from pathlib import Path
from random import Random
from typing import Literal

from bench.generate import REFORM_DATE, SEEDS, generate, value_makers
from bench.latency import percentile, worst_inputs
from garim import Policy, StreamMasker

CHUNK_SIZE = 4
SEED = 20261226
REPEATS = 200  # 값을 바꿔 가며 같은 답변을 여러 번 넣는다

KOREAN_P95_TARGET = 30
MAX_TARGET = 64

_BENCH = Path(__file__).parent
RESULT_PATH = _BENCH / "results" / "hold.json"
POLICY = Policy(rrn_reform_date=REFORM_DATE)

AnswerSet = Literal["korean", "mixed"]


def load_answers(name: AnswerSet, repeats: int = 1) -> list[str]:
    """답변 예문의 빈칸을 합성 값으로 채운다."""
    templates = (_BENCH / "templates" / f"answers_{name}.txt").read_text().split("\n---\n")
    rng = Random(SEED)
    makers = value_makers()
    answers = []
    for index in range(repeats):
        for template in templates:
            answer = template
            for kind, make in makers.items():
                while (slot := f"{{{kind.value}}}") in answer:
                    answer = answer.replace(slot, make(rng, index), 1)
            answers.append(answer)
    return answers


def held_sizes(text: str) -> list[int]:
    """조각을 넣은 직후 붙잡고 있던 글자 수. 0자인 순간은 뺀다."""
    masker = StreamMasker(POLICY)
    sizes = []
    for start in range(0, len(text), CHUNK_SIZE):
        masker.feed(text[start : start + CHUNK_SIZE])
        sizes.append(masker.held)
    masker.finish()
    return [size for size in sizes if size]


def summarize(sizes_by_answer: Iterable[list[int]]) -> dict[str, int]:
    collected = list(sizes_by_answer)
    sizes = [size for sizes in collected for size in sizes]
    return {
        "answers": len(collected),
        "held_moments": len(sizes),
        "p50": percentile(sizes, 50),
        "p95": percentile(sizes, 95),
        "max": max(sizes),
    }


def run() -> dict[str, object]:
    rng = Random(SEED)
    stress = [sample.text for sample in generate("test", SEEDS["test"])]
    for texts in worst_inputs(rng, 100).values():
        stress += texts
    stress += ["u" * 300 + "@" + "sub-domain." * 30 + "example.com"]
    sets = {
        "korean": load_answers("korean", REPEATS),
        "mixed": load_answers("mixed", REPEATS),
        "stress": stress,
    }
    measured = {name: summarize(map(held_sizes, texts)) for name, texts in sets.items()}
    within_max = all(result["max"] <= MAX_TARGET for result in measured.values())
    result = {
        "chunk_size": CHUNK_SIZE,
        "seed": SEED,
        "target": {"korean_p95": KOREAN_P95_TARGET, "max": MAX_TARGET},
        "pass": within_max and measured["korean"]["p95"] <= KOREAN_P95_TARGET,
        "answers": measured,
    }
    RESULT_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result
