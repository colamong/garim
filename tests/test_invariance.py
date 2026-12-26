"""어떻게 쪼개 넣어도 일괄 결과와 같다(설계 9.3절)."""

import os
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from random import Random

import pytest

from garim import Action, Kind, Masked, Policy, StreamMasker, mask
from garim.detectors.base import WINDOW
from tests import fakes
from tests.splits import random_splits, two_splits
from tests.texts import random_text

RANDOM_SPLITS = int(os.environ.get("GARIM_SPLITS", "5000"))

POLICIES = [
    Policy(),
    Policy(thresholds=dict.fromkeys(Kind, 0)),
    Policy(rrn_reform_date=date(2095, 10, 5), thresholds={Kind.RRN: 60, Kind.PHONE: 61}),
    Policy(actions=dict.fromkeys([Kind.RRN, Kind.PHONE, Kind.PRIVATE_IP], Action.GENERALIZE)),
]

EXAMPLES = [
    "번호는 900101-3000001입니다",
    "주민번호 9001013000002, 010-0000-0000.",
    "(031) 000-0000/+82 10 0000 0000",
    "02)000-0000 900101-3000001-2",
    "０１０－００００－００００😀1900101-3000001",
    "카드 4111-1111-1111-1111, 4111 1111 1111 1111 0",
    "계좌 110-000-000001, 110-000-000002, 거래번호 110000000003",
    "http://192.168.0.1:8080/ 10.0.0.256 172.31.0.1.",
    "user@example.com. git@example.com:org/repo pkg@1.2.3",
    "",
]


class ChunkByChunkMasker:
    """조각마다 따로 검사하는 잘못된 구현. 시험이 이것을 잡아내야 한다."""

    held = 0

    def __init__(self, policy: Policy) -> None:
        self._policy = policy

    def feed(self, chunk: str) -> Masked:
        return mask(chunk, self._policy)

    def finish(self) -> Masked:
        return Masked("", ())


@dataclass
class Report:
    runs: int = 0
    masked: int = 0
    max_held: int = 0
    mismatches: list[list[str]] = field(default_factory=list)


def compare_with_batch(
    make_masker: Callable[[Policy], StreamMasker | ChunkByChunkMasker],
    cases: Iterable[tuple[list[str], Policy]],
) -> Report:
    report = Report()
    for chunks, policy in cases:
        masker = make_masker(policy)
        outputs = []
        for chunk in chunks:
            outputs.append(masker.feed(chunk))
            report.max_held = max(report.max_held, masker.held)
        outputs.append(masker.finish())
        streamed = Masked(
            "".join(output.text for output in outputs),
            tuple(finding for output in outputs for finding in output.findings),
        )
        expected = mask("".join(chunks), policy)
        report.runs += 1
        report.masked += len(expected.findings)
        if streamed != expected:
            report.mismatches.append(chunks)
    return report


def random_cases(seed: int, count: int) -> Iterable[tuple[list[str], Policy]]:
    rng = Random(seed)
    for _ in range(count):
        yield random_splits(random_text(rng), rng), rng.choice(POLICIES)


def assert_same(report: Report) -> None:
    print(f"runs={report.runs} findings={report.masked} max_held={report.max_held}")
    assert report.mismatches == []
    assert report.masked > 0
    assert report.max_held <= WINDOW


def test_random_splits():
    assert_same(compare_with_batch(StreamMasker, random_cases(3, RANDOM_SPLITS)))


def test_one_character_at_a_time():
    rng = Random(4)
    texts = [*EXAMPLES, *(random_text(rng) for _ in range(1000))]
    cases = ((list(text), policy) for text in texts for policy in POLICIES)
    assert_same(compare_with_batch(StreamMasker, cases))


def test_every_two_way_split():
    rng = Random(5)
    texts = [*EXAMPLES, *(random_text(rng)[:120] for _ in range(100))]
    cases = (
        (chunks, policy) for text in texts for chunks in two_splits(text) for policy in POLICIES
    )
    assert_same(compare_with_batch(StreamMasker, cases))


@pytest.mark.parametrize(
    "cases",
    [
        list(random_cases(3, 1000)),
        [(list(text), Policy()) for text in EXAMPLES],
        [(chunks, Policy()) for text in EXAMPLES for chunks in two_splits(text)],
    ],
    ids=["random", "one-character", "two-way"],
)
def test_checking_chunks_separately_is_caught(cases):
    assert compare_with_batch(ChunkByChunkMasker, cases).mismatches


def test_values_longer_than_the_window():
    rng = Random(6)

    def long_value() -> str:
        size = rng.choice([1, 40, 200])
        return rng.choice(
            [
                fakes.jwt(rng),
                fakes.secret(rng.choice(fakes.NAMES), rng) + "aB9_-" * size,
                "user@" + "sub." * size + "example.com",
                "user@" + "b" * rng.randint(50, 64) + ".com",
                "u" * rng.randint(50, 70) + "@example.com",
            ]
        )

    def cases():
        for _ in range(RANDOM_SPLITS):
            after = rng.choice(["", ".", "..", ". ", "입니다", "-", "@", " 010-0000-0000"])
            text = random_text(rng) + long_value() + after + random_text(rng)
            yield random_splits(text, rng), rng.choice(POLICIES)

    assert_same(compare_with_batch(StreamMasker, cases()))


ALNUM_LINE_LENGTH = 1_000_000


@pytest.mark.parametrize("chunk_size", [ALNUM_LINE_LENGTH, 1000])
def test_time_grows_linearly_on_one_long_line(chunk_size):
    alphabet = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    line = "".join(Random(7).choices(alphabet, k=ALNUM_LINE_LENGTH))

    def seconds(text: str) -> float:
        best = float("inf")
        for _ in range(3):
            masker = StreamMasker()
            started = time.perf_counter()
            for start in range(0, len(text), chunk_size):
                masker.feed(text[start : start + chunk_size])
            masker.finish()
            best = min(best, time.perf_counter() - started)
        return best

    assert seconds(line) <= 2.5 * seconds(line[: ALNUM_LINE_LENGTH // 2])
