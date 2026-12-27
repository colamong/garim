"""1KB 입력의 `mask` 지연을 잰다(설계 9.4절)."""

import gc
import json
import math
import platform
import subprocess
import time
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path
from random import Random

from garim import Kind, mask
from garim.detectors import DETECTORS

INPUT_BYTES = 1024
WARMUP_CALLS = 1_000
CALLS = 100_000
# 설계에 없는 참고용 입력이다. 1회가 느려 횟수를 줄인다.
EXTRA_CALLS = {"number_like": 10_000}
DISTINCT_INPUTS = 1_000
SEED = 20261226
RESULT_PATH = Path(__file__).parent / "results" / "latency.json"

ALNUM = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"

SENTENCES = [
    "문의하신 내용은 담당 부서에 전달했고, 처리 결과는 문자로 알려 드리겠습니다. ",
    "아래 순서대로 설정을 바꾸면 응답 속도가 약 15% 빨라집니다. ",
    "2026-12-26 기준 재고는 1,284개이며 다음 입고는 1월 3일입니다. ",
    "먼저 `uv sync`를 실행한 뒤 서버를 다시 시작해 주세요. ",
    "The request timed out after 30 seconds, so the client retried it 3 times. ",
    "주문하신 상품은 3~5일 안에 도착합니다. 대표번호는 1588-0000입니다. ",
    "- 첫째, 입력 길이를 줄입니다.\n- 둘째, 캐시를 켭니다.\n",
    "버전 2.14.3부터는 이 옵션이 기본으로 켜져 있습니다. ",
]


def typical_inputs(rng: Random, count: int) -> list[str]:
    """70%는 검출 없음, 30%는 주민번호나 전화번호를 1~3개 포함한다."""
    texts = []
    for index in range(count):
        found = 0 if index % 10 < 7 else index // 10 % 3 + 1
        texts.append(_typical_text(rng, found))
    rng.shuffle(texts)
    return texts


def worst_inputs(rng: Random, count: int) -> dict[str, list[str]]:
    """설계가 정한 영문·숫자 입력과, 모든 자리가 번호 후보로 보이는 입력."""
    return {
        "alnum": ["".join(rng.choices(ALNUM, k=INPUT_BYTES)) for _ in range(count)],
        "number_like": [_fit("".join(_near_miss(rng) for _ in range(100))) for _ in range(count)],
    }


def percentile(values: Sequence[int], percent: float) -> int:
    ordered = sorted(values)
    return ordered[math.ceil(len(ordered) * percent / 100) - 1]


def measure(
    texts: Sequence[str], calls: int = CALLS, warmup: int = WARMUP_CALLS
) -> dict[str, float | int]:
    for index in range(warmup):
        mask(texts[index % len(texts)])
    clock = time.perf_counter_ns
    durations = [0] * calls
    for index in range(calls):
        text = texts[index % len(texts)]
        started = clock()
        mask(text)
        durations[index] = clock() - started
    return {
        "calls": calls,
        "p50_ms": _ms(percentile(durations, 50)),
        "p99_ms": _ms(percentile(durations, 99)),
        "max_ms": _ms(max(durations)),
    }


def build_inputs(count: int = DISTINCT_INPUTS) -> dict[str, list[str]]:
    rng = Random(SEED)
    return {"typical": typical_inputs(rng, count), **worst_inputs(rng, count)}


def run(path: Path = RESULT_PATH) -> dict[str, object]:
    result = {
        "garim": version("garim"),
        "cpu": _cpu_name(),
        "python": f"{platform.python_implementation()} {platform.python_version()}",
        "platform": f"{platform.system()} {platform.machine()}",
        "gc_enabled": gc.isenabled(),
        "threads": 1,
        "input_bytes": INPUT_BYTES,
        "warmup_calls": WARMUP_CALLS,
        "seed": SEED,
        "detectors": [Kind(detector.kind).value for detector in DETECTORS],
        "inputs": {
            name: measure(texts, EXTRA_CALLS.get(name, CALLS))
            for name, texts in build_inputs().items()
        },
    }
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result


def _typical_text(rng: Random, found: int) -> str:
    values = "".join(f"확인된 값은 {_value(rng)}입니다. " for _ in range(found))
    filler = "".join(rng.choices(SENTENCES, k=30))
    room = INPUT_BYTES - len(values.encode())
    before = _fit(filler, rng.randrange(room))
    after = _fit(filler, room - len(before.encode()))
    return before + values + after


def _value(rng: Random) -> str:
    if rng.random() < 0.5:
        return f"010-0000-{rng.randrange(10_000):04}"
    return f"9{rng.randrange(10)}0101-{rng.choice('34')}{rng.randrange(1_000_000):06}"


def _near_miss(rng: Random) -> str:
    return rng.choice(["010-0000-000 ", "900101-300000 ", "02 000 000 ", "+82 10 0000 "])


def _fit(text: str, size: int = INPUT_BYTES) -> str:
    """UTF-8 `size`바이트로 자르고, 글자 중간이면 공백으로 채운다."""
    cut = text.encode()[:size].decode(errors="ignore")
    return cut + " " * (size - len(cut.encode()))


def _cpu_name() -> str:
    if platform.system() == "Darwin":
        command = ["sysctl", "-n", "machdep.cpu.brand_string"]
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith("model name"):
            return line.partition(":")[2].strip()
    return platform.processor()


def _ms(nanoseconds: int) -> float:
    return round(nanoseconds / 1_000_000, 4)
