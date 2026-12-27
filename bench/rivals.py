"""다른 도구와 같은 조건으로 견준다(설계 9.5절).

    uv run --no-project --with-requirements bench/rivals.txt --with-editable . \\
        python -m bench.rivals settings            # dev 로 상대의 설정을 고른다
    … python -m bench.rivals compare <이름>        # results/rivals-<이름>.json 에 남긴다

상대 패키지는 여기서만 쓴다. garim의 의존성도, 개발 의존성도 아니다.
"""

import argparse
import functools
import json
import re
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from random import Random

from bench.corpora import Document, Span, load
from garim import Finding, Kind, StreamMasker, scan

RESULTS = Path(__file__).parent / "results"
SETTINGS_PATH = RESULTS / "rivals-settings.json"

KINDS = ("rrn", "phone", "email", "card", "account")
EXTRA_KINDS = ("passport", "driver_license")  # 상대의 설정을 고를 때는 넣지 않는다
COMMON_KINDS = ("rrn", "phone", "email", "card")  # 네 도구가 모두 지원한다
CHUNK_SIZE = 4
OVERLAP = 64  # garim이 붙잡는 글자 수의 상한과 같다
RESAMPLES = 1000
SEED = 20261228

Find = Callable[[str], list[Span]]


@dataclass(frozen=True, slots=True)
class Tool:
    package: str
    kinds: frozenset[str]
    settings: dict[str, Callable[[], Find]]


# --- 채점 ---


@dataclass(slots=True)
class Tally:
    gold: int = 0
    recalled: int = 0
    found: int = 0
    correct: int = 0

    def add(self, other: "Tally") -> None:
        self.gold += other.gold
        self.recalled += other.recalled
        self.found += other.found
        self.correct += other.correct

    @property
    def recall(self) -> float:
        return self.recalled / self.gold if self.gold else 0.0

    @property
    def precision(self) -> float:
        return self.correct / self.found if self.found else 0.0

    @property
    def f1(self) -> float:
        total = self.recall + self.precision
        return 2 * self.recall * self.precision / total if total else 0.0


Tallies = dict[str, dict[str, Tally]]  # 문장 틀 → 항목 → 셈


def tally(documents: Iterable[Document], predictions: Iterable[Sequence[Span]]) -> Tallies:
    result: Tallies = defaultdict(lambda: defaultdict(Tally))
    for document, found in zip(documents, predictions, strict=True):
        cluster = result[document.cluster]
        masked = _positions(found)
        for gold in document.gold:
            cluster[gold.kind].gold += 1
            cluster[gold.kind].recalled += masked.issuperset(range(gold.start, gold.end))
        for span in found:
            cluster[span.kind].found += 1
            cluster[span.kind].correct += any(
                gold.kind == span.kind and gold.start < span.end and span.start < gold.end
                for gold in document.gold
            )
    return result


def total(tallies: Tallies, kinds: Iterable[str], clusters: Iterable[str] | None = None) -> Tally:
    wanted = tuple(kinds)
    result = Tally()
    for cluster in tallies if clusters is None else clusters:
        for kind in wanted:
            if counted := tallies.get(cluster, {}).get(kind):
                result.add(counted)
    return result


def f1_difference(
    ours: Tallies, theirs: Tallies, kind: str, clusters: Sequence[str]
) -> tuple[float, float]:
    """F1 차이(garim - 상대)의 95% 구간. 문장 틀을 다시 뽑는다."""
    rng = Random(SEED)
    # 이 항목이 나오지 않는 틀은 결과를 바꾸지 않지만, 뽑히는 수는 바꾸므로 함께 뽑는다.
    differences = sorted(
        total(ours, [kind], drawn).f1 - total(theirs, [kind], drawn).f1
        for drawn in (rng.choices(clusters, k=len(clusters)) for _ in range(RESAMPLES))
    )
    tail = RESAMPLES * 25 // 1000
    return differences[tail], differences[-tail - 1]


def verdict(interval: tuple[float, float]) -> str:
    low, high = interval
    return "이김" if low > 0 else "짐" if high < 0 else "비김"


def _positions(spans: Iterable[Span | Finding]) -> set[int]:
    return {position for span in spans for position in range(span.start, span.end)}


# --- 스트리밍 ---


@dataclass(frozen=True, slots=True)
class Streamed:
    masked: list[set[int]]  # 문서마다 가려진 채 나간 글자의 위치
    first_output: list[int]  # 문서마다 첫 출력이 나올 때까지 받은 글자 수


def stream_whole(documents: Sequence[Document], predictions: Iterable[Sequence[Span]]) -> Streamed:
    """끝까지 모은 뒤 한 번에 처리한다."""
    return Streamed([_positions(found) for found in predictions], [len(d.text) for d in documents])


def stream_pieces(documents: Sequence[Document], find: Find) -> Streamed:
    """조각마다 따로 처리한다."""
    cached = functools.cache(lambda piece: tuple(find(piece)))
    masked = [
        {
            start + position
            for start in range(0, len(document.text), CHUNK_SIZE)
            for position in _positions(cached(document.text[start : start + CHUNK_SIZE]))
        }
        for document in documents
    ]
    return Streamed(masked, [min(CHUNK_SIZE, len(document.text)) for document in documents])


def stream_overlap(documents: Sequence[Document], find: Find) -> Streamed:
    """마지막 64자를 붙잡고, 조각이 올 때마다 이미 내보낸 64자와 함께 다시 검사한다.

    검출한 값이 내보낼 자리에 걸치면 값의 시작까지 더 붙잡는다.
    """
    streamed = Streamed([], [])
    for document in documents:
        text = document.text
        masked: set[int] = set()
        released, first = 0, len(text)
        for received in _received(text):
            limit = received if received == len(text) else received - OVERLAP
            if limit <= released:
                continue
            start = max(0, released - OVERLAP)
            found = [(start + span.start, start + span.end) for span in find(text[start:received])]
            for span_start, span_end in sorted(found, reverse=True):
                if span_start < limit < span_end:
                    limit = max(released, span_start)
            masked |= {
                position
                for span_start, span_end in found
                for position in range(max(span_start, released), min(span_end, limit))
            }
            if limit > released == 0:
                first = received
            released = limit
        streamed.masked.append(masked)
        streamed.first_output.append(first)
    return streamed


def stream_garim(documents: Sequence[Document]) -> Streamed:
    """실제로 조각을 넣는다. 돌려준 검출 결과가 나간 글과 맞는지도 확인한다."""
    streamed = Streamed([], [])
    for document in documents:
        text, masker = document.text, StreamMasker()
        output, findings, first = "", [], len(text)
        for start in range(0, len(text), CHUNK_SIZE):
            result = masker.feed(text[start : start + CHUNK_SIZE])
            if result.text and not output:
                first = min(start + CHUNK_SIZE, len(text))
            output += result.text
            findings += result.findings
        result = masker.finish()
        output += result.text
        findings += result.findings
        if not _is_output_of(output, text, findings):
            raise AssertionError("나간 글과 검출 결과가 맞지 않습니다")
        streamed.masked.append(_positions(findings))
        streamed.first_output.append(first)
    return streamed


def summarize_stream(
    documents: Sequence[Document], streamed: Streamed, supported: Iterable[str]
) -> dict[str, object]:
    """모든 도구가 지원하는 항목과 이 도구가 지원하는 항목을 따로 센다."""
    return {
        "common": _leaks(documents, streamed.masked, COMMON_KINDS),
        "supported": _leaks(documents, streamed.masked, supported),
        "first_output_median": statistics.median(streamed.first_output),
    }


def _leaks(
    documents: Sequence[Document], masked: Sequence[set[int]], kinds: Iterable[str]
) -> dict[str, float]:
    wanted = frozenset(kinds)
    leaked = characters = 0
    for document, positions in zip(documents, masked, strict=True):
        gold = _positions(span for span in document.gold if span.kind in wanted)
        characters += len(gold)
        leaked += len(gold - positions)
    rate = round(leaked / characters, 4) if characters else 0.0
    return {"leaked": leaked, "gold_characters": characters, "rate": rate}


def _received(text: str) -> Iterable[int]:
    """조각을 하나씩 넣을 때마다 받은 글자 수."""
    return (min(start + CHUNK_SIZE, len(text)) for start in range(0, len(text), CHUNK_SIZE))


def _is_output_of(output: str, text: str, findings: Sequence[Finding]) -> bool:
    """`output`이 `text`에서 검출한 구간만 표식으로 바꾼 글인지 본다."""
    pattern, end = "", 0
    for finding in findings:
        pattern += re.escape(text[end : finding.start]) + r"\[[^\[\]]+\]"
        end = finding.end
    return re.fullmatch(pattern + re.escape(text[end:]), output) is not None


# --- 도구 ---


def _garim() -> Find:
    return lambda text: [Span(f.kind.value, f.start, f.end) for f in scan(text)]


def _ko_pii(mode: str) -> Callable[[], Find]:
    kinds = {
        **{"RRN": "rrn", "FRN": "rrn", "PHONE": "phone", "FAX": "phone", "EMAIL": "email"},
        **{"CARD": "card", "ACCOUNT": "account", "PASSPORT": "passport"},
        "DRIVER_LICENSE": "driver_license",
    }

    def build() -> Find:
        from ko_pii import Anonymizer, ProcessingMode

        tool = Anonymizer(mode=ProcessingMode[mode], strategy="redact")

        def find(text: str) -> list[Span]:
            return [
                Span(kinds.get(d.detection.label, "other"), d.detection.start, d.detection.end)
                for d in tool.process(text).detections
                if d.action.name == "BLOCK"  # 나머지는 원문이 그대로 나간다
            ]

        return find

    return build


def _pyveil(level: str, strict: bool) -> Callable[[], Find]:
    kinds = {
        **{"KR_RRN": "rrn", "PHONE": "phone", "EMAIL": "email", "CREDIT_CARD": "card"},
        "KR_BANK_ACCOUNT": "account",
    }

    def build() -> Find:
        from pyveil import Level, Veil
        from pyveil.rulepacks.kr import korean_pii_rules

        rules = korean_pii_rules(strict_checksum=strict)
        tool = Veil(secret=b"x" * 32, level=Level[level], rules=rules)
        return lambda text: [
            Span(kinds.get(f.type, "other"), f.start, f.end)
            for f in tool.redact_text(text).findings
        ]

    return build


@functools.cache
def _presidio_nlp():
    from presidio_analyzer.nlp_engine import SpacyNlpEngine

    engine = SpacyNlpEngine(models=[{"lang_code": "ko", "model_name": "ko_core_news_sm"}])
    engine.load()
    return engine


def _presidio(threshold: float, leniency: int) -> Callable[[], Find]:
    kinds = {
        **{"KR_RRN": "rrn", "KR_FRN": "rrn", "PHONE_NUMBER": "phone", "EMAIL_ADDRESS": "email"},
        **{"CREDIT_CARD": "card", "KR_PASSPORT": "passport"},
        "KR_DRIVER_LICENSE": "driver_license",
    }

    def build() -> Find:
        from presidio_analyzer import AnalyzerEngine, RecognizerRegistry
        from presidio_analyzer import predefined_recognizers as known

        registry = RecognizerRegistry(supported_languages=["ko"])
        for recognizer in (
            known.KrRrnRecognizer(),
            known.KrFrnRecognizer(),
            known.KrPassportRecognizer(),
            known.KrDriverLicenseRecognizer(),
            known.EmailRecognizer(supported_language="ko"),
            known.CreditCardRecognizer(supported_language="ko"),
            known.PhoneRecognizer(
                supported_language="ko", supported_regions=("KR",), leniency=leniency
            ),
        ):
            registry.add_recognizer(recognizer)
        engine = AnalyzerEngine(
            registry=registry, nlp_engine=_presidio_nlp(), supported_languages=["ko"]
        )
        return lambda text: [
            Span(kinds[r.entity_type], r.start, r.end)
            for r in engine.analyze(text, language="ko", score_threshold=threshold)
        ]

    return build


_ALL = frozenset(KINDS + EXTRA_KINDS)

RIVALS = {
    "ko-pii": Tool(
        "ko-pii",
        _ALL,
        # AUDIT 은 아무것도 가리지 않는 모드라 뺀다.
        {mode: _ko_pii(mode) for mode in ("PARANOID", "STRICT", "BALANCED", "PERMISSIVE")},
    ),
    "presidio": Tool(
        "presidio-analyzer",
        _ALL - {"account"},
        {
            f"threshold={threshold},leniency={leniency}": _presidio(threshold, leniency)
            for threshold in (0.0, 0.3, 0.5)
            for leniency in range(4)
        },
    ),
    "pyveil": Tool(
        "pyveil",
        frozenset(KINDS),
        {
            f"{level},{'strict' if strict else 'relaxed'}": _pyveil(level, strict)
            for level in ("LOW", "HIGH")
            for strict in (True, False)
        },
    ),
}


# --- 실행 ---


def choose_settings() -> dict[str, object]:
    documents = load("dev")
    result = {}
    for name, tool in RIVALS.items():
        scores = {}
        for setting, build in tool.settings.items():
            found = [*map(build(), (document.text for document in documents))]
            scores[setting] = round(total(tally(documents, found), KINDS).f1, 4)
            print(name, setting, scores[setting], flush=True)
        result[name] = {
            "version": version(tool.package),
            "chosen": max(scores, key=scores.__getitem__),
            "f1": scores,
        }
    _write(SETTINGS_PATH, result)
    return result


def compare(split: str) -> dict[str, object]:
    documents = load(split)
    texts = [document.text for document in documents]
    clusters = sorted({document.cluster for document in documents})
    chosen = json.loads(SETTINGS_PATH.read_text())

    found = [*map(_garim(), texts)]
    ours = tally(documents, found)
    our_kinds = frozenset(kind.value for kind in Kind) & _ALL
    tools = {
        "garim": {
            "version": version("garim"),
            "kinds": _kinds(ours, our_kinds),
            "stream": summarize_stream(documents, stream_garim(documents), our_kinds),
        }
    }
    for name, tool in RIVALS.items():
        setting = chosen[name]["chosen"]
        find = tool.settings[setting]()
        found = [*map(find, texts)]
        theirs = tally(documents, found)
        kinds = _kinds(theirs, tool.kinds)
        for kind in sorted(tool.kinds & our_kinds):
            interval = f1_difference(ours, theirs, kind, clusters)
            kinds[kind]["garim_minus_this_ci95"] = [round(bound, 4) for bound in interval]
            kinds[kind]["garim"] = verdict(interval)
        tools[name] = {
            "version": version(tool.package),
            "setting": setting,
            "kinds": kinds,
            **{
                way: summarize_stream(documents, streamed, tool.kinds)
                for way, streamed in (
                    ("stream_whole", stream_whole(documents, found)),
                    ("stream_overlap", stream_overlap(documents, find)),
                    ("stream_pieces", stream_pieces(documents, find)),
                )
            },
        }
        print(split, name, flush=True)
    gold = Counter(span.kind for document in documents for span in document.gold)
    return {
        "documents": len(documents),
        "clusters": len(clusters),
        "gold": dict(sorted(gold.items())),
        "tools": tools,
    }


def _kinds(tallies: Tallies, supported: Iterable[str]) -> dict[str, dict[str, object]]:
    result = {}
    for kind in sorted(supported):
        counted = total(tallies, [kind])
        result[kind] = {
            "recall": round(counted.recall, 4),
            "precision": round(counted.precision, 4),
            "f1": round(counted.f1, 4),
            "counts": [counted.recalled, counted.gold, counted.correct, counted.found],
        }
    return result


def _write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m bench.rivals")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("settings", help="dev 로 상대의 설정을 고른다")
    compared = commands.add_parser("compare", help="시험 몫으로 견준다")
    compared.add_argument("name", help="results/rivals-<이름>.json 에 남긴다")
    arguments = parser.parse_args()
    if arguments.command == "settings":
        choose_settings()
    else:
        result = {split: compare(split) for split in ("test", "kdpii")}
        _write(RESULTS / f"rivals-{arguments.name}.json", result)


if __name__ == "__main__":
    main()
