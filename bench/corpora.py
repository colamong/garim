"""다른 사람이 만든 정답 데이터(설계 9.5절). 고정한 커밋에서 내려받아 해시를 확인한다."""

import hashlib
import json
import urllib.request
from dataclasses import dataclass
from pathlib import Path

CACHE = Path(__file__).parent / "data" / "external"

_K_PII_BENCH = (
    "https://huggingface.co/datasets/woohyun212/k-pii-bench"
    "/resolve/844f92f7beba98fa964f957ba324017e82451701/data"
)
_KDPII = (
    "https://huggingface.co/datasets/1T/veil-pii-ko-stress"
    "/resolve/1a3106d85d5bfd3851128ce14535a27038f051a4/leakage"
)

_KINDS = {
    **{"KR_RRN": "rrn", "RRN": "rrn", "FRN": "rrn"},
    **{"KR_PHONE_NUMBER": "phone", "PHONE": "phone"},
    **{"EMAIL_ADDRESS": "email", "EMAIL": "email"},
    **{"CREDIT_CARD": "card", "CARD_NUMBER": "card"},
    **{"KR_BANK_ACCOUNT": "account", "ACCOUNT_NUMBER": "account"},
    **{"KR_PASSPORT": "passport", "PASSPORT": "passport"},
    **{"KR_DRIVER_LICENSE": "driver_license", "DRIVER_LICENSE": "driver_license"},
}


@dataclass(frozen=True, slots=True)
class Span:
    kind: str
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class Document:
    text: str
    gold: tuple[Span, ...]
    cluster: str  # 다시 뽑을 때 함께 움직이는 단위


@dataclass(frozen=True, slots=True)
class _Source:
    url: str
    sha256: str
    limit: int | None  # None이면 전부 쓴다


SOURCES = {
    "dev": _Source(
        f"{_K_PII_BENCH}/dev.jsonl",
        "2f056ea7eb4a55054aeeb278416b088b02a7fc0254a8afbfd5c9ede4deffa493",
        2000,
    ),
    "test": _Source(
        f"{_K_PII_BENCH}/test_track_a.jsonl",
        "219c023f69832f9089d59df00368320fc76be81e05ee602cf0909289cd456add",
        4000,
    ),
    "kdpii": _Source(
        f"{_KDPII}/kdpii_test_dedup.jsonl",
        "2567966e4dd3452ec2994090a3b5a085314c056cf4df5ed4b3d57ab31150023d",
        None,
    ),
}


def load(name: str) -> list[Document]:
    source = SOURCES[name]
    rows = [json.loads(line) for line in _fetch(name, source).splitlines()]
    if source.limit is not None:
        rows.sort(key=lambda row: hashlib.sha256(row["doc_id"].encode()).digest())
        rows = rows[: source.limit]
    return [_document(row) for row in rows]


def _document(row: dict) -> Document:
    labelled = [(e["type"], e) for e in row.get("entities", ())]
    labelled += [(s["label"], s) for s in row.get("spans", ())]
    gold = tuple(
        Span(_KINDS[label], span["start"], span["end"])
        for label, span in labelled
        if label in _KINDS
    )
    return Document(row["text"], gold, row.get("template_id") or row["id"])


def _fetch(name: str, source: _Source) -> bytes:
    path = CACHE / f"{name}.jsonl"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(source.url) as response:
            data = response.read()
        _require_hash(name, data, source.sha256)
        path.write_bytes(data)
        return data
    data = path.read_bytes()
    _require_hash(name, data, source.sha256)
    return data


def _require_hash(name: str, data: bytes, expected: str) -> None:
    if hashlib.sha256(data).hexdigest() != expected:
        raise RuntimeError(f"{name} 데이터의 해시가 다릅니다")
