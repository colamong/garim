"""다른 버전의 소스와 지연을 번갈아 재고, 20% 넘게 느리면 실패한다(설계 9.4절).

`python -m bench.compare <기준 버전의 src 폴더>`
"""

import argparse
import json
import os
import statistics
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).parent.parent
MAX_RATIO = 1.2
ROUNDS = 11
CALLS = 300
WARMUP_CALLS = 100
DISTINCT_INPUTS = 100
CHILD_CODE = "import sys; from bench.compare import print_timings; print_timings(int(sys.argv[1]))"

Timings = dict[str, float]


def measure_source(source: Path, calls: int = CALLS) -> Timings:
    """`source`의 garim을 새 프로세스에서 재고 입력별 p50(ms)을 돌려준다."""
    package = source.resolve() / "garim" / "__init__.py"
    if not package.is_file():
        raise FileNotFoundError(package)
    child = subprocess.run(
        [sys.executable, "-c", CHILD_CODE, str(calls)],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(source.resolve())},
        stdout=subprocess.PIPE,
        text=True,
        check=True,
    )
    result = json.loads(child.stdout)
    if Path(result["package"]).resolve() != package:
        raise RuntimeError(f"다른 garim을 쟀습니다: {result['package']}")
    return result["p50_ms"]


def print_timings(calls: int) -> None:
    import garim
    from bench import latency

    p50 = {
        name: latency.measure(texts, calls, WARMUP_CALLS)["p50_ms"]
        for name, texts in latency.build_inputs(DISTINCT_INPUTS).items()
    }
    print(json.dumps({"package": garim.__file__, "p50_ms": p50}))


def compare(base: Sequence[Timings], head: Sequence[Timings]) -> Timings:
    """입력별로 회차 중앙값의 비율(새 버전 / 기준)을 구한다."""
    return {name: _median(head, name) / _median(base, name) for name in base[0]}


def slower_inputs(ratios: Timings) -> list[str]:
    return [name for name, ratio in ratios.items() if ratio > MAX_RATIO]


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m bench.compare")
    parser.add_argument("base", type=Path, help="기준 버전의 src 폴더")
    parser.add_argument("--rounds", type=int, default=ROUNDS)
    parser.add_argument("--calls", type=int, default=CALLS)
    arguments = parser.parse_args()

    base, head = [], []
    for _ in range(arguments.rounds):
        base.append(measure_source(arguments.base, arguments.calls))
        head.append(measure_source(ROOT / "src", arguments.calls))

    ratios = compare(base, head)
    for name, ratio in ratios.items():
        print(f"{name}: {_median(base, name):.4f}ms -> {_median(head, name):.4f}ms ({ratio:.2f}배)")
    slower = slower_inputs(ratios)
    if slower:
        print(f"기준보다 {MAX_RATIO}배 넘게 느린 입력: {', '.join(slower)}")
    return 1 if slower else 0


def _median(rounds: Sequence[Timings], name: str) -> float:
    return statistics.median(timings[name] for timings in rounds)


if __name__ == "__main__":
    sys.exit(main())
