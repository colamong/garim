"""저장된 측정 결과로 README의 표를 만든다. 측정은 하지 않는다."""

import json
from pathlib import Path

from garim import Kind

START = "<!-- bench:start -->"
END = "<!-- bench:end -->"

_ROOT = Path(__file__).parent.parent
RESULTS = _ROOT / "bench" / "results"
COMPARISON = "rivals-v0.2.0"
README_PATH = _ROOT / "README.md"

KIND_NAMES = {
    Kind.SECRET: "비밀값",
    Kind.EMAIL: "이메일",
    Kind.RRN: "주민·외국인등록번호",
    Kind.CARD: "카드번호",
    Kind.PHONE: "전화번호",
    Kind.DRIVER_LICENSE: "운전면허번호",
    Kind.PASSPORT: "여권번호",
    Kind.ACCOUNT: "계좌번호",
    Kind.PRIVATE_IP: "사설 IP",
}
GROUP_NAMES = {
    "rrn/gold/separator": "주민번호, 구분자 있음",
    "rrn/gold/word": "주민번호, 구분자 없이 앞에 단어만 있음",
    "rrn/gold/bare": "주민번호, 구분자도 단어도 없음",
    "card/gold/mistyped": "카드, 숫자가 틀렸지만 앞에 단어가 있음",
    "passport/gold/before": "여권, 단어가 번호 앞",
    "passport/gold/after": "여권, 단어가 번호 뒤",
    "passport/gold/bare": "여권, 단어 없음",
    "account/gold/before": "계좌, 단어가 번호 앞",
    "account/gold/after": "계좌, 단어가 번호 뒤",
}
INPUT_NAMES = {
    "typical": "일반 (70%는 검출 없음, 30%는 1~3개)",
    "alnum": "영문·숫자만 가득함",
    "number_like": "번호 모양만 가득함",
}
ANSWER_NAMES = {
    "korean": "한국어 답변",
    "mixed": "영문·코드·URL이 섞인 답변",
    "stress": "시험용 데이터와 최악 입력",
}


SPLIT_NAMES = {"test": "K-PII-Bench 문서", "kdpii": "KDPII 대화"}
RIVAL_NAMES = {"garim": "garim", "ko-pii": "ko-pii", "presidio": "Presidio", "pyveil": "pyveil"}
STREAMING_WAYS = {
    "stream": "후보만 붙잡음",
    "stream_whole": "끝까지 모아 처리",
    "stream_overlap": "64자 겹침",
    "stream_pieces": "조각마다 처리",
}


def run() -> dict[str, object]:
    """README의 표시 사이를 새 표로 바꾼다."""
    before = README_PATH.read_text()
    after = replace_section(before, build_tables())
    README_PATH.write_text(after)
    return {"readme_changed": before != after}


def replace_section(text: str, section: str) -> str:
    head, start, rest = text.partition(START)
    _, end, tail = rest.partition(END)
    if not start or not end:
        raise ValueError(f"{START} and {END} must both appear, in this order")
    return f"{head}{START}\n{section.strip()}\n{END}{tail}"


def build_tables() -> str:
    accuracy, hold, latency = (_load(name) for name in ("accuracy", "hold", "latency"))
    return "\n\n".join(
        [
            "**정확도** (항목마다 합성 정답 300건, 비슷한 가짜 300건. 괄호는 95% 신뢰구간)",
            _accuracy_table(accuracy),
            "묶음에 따라 재현율이 다릅니다.",
            _group_table(accuracy),
            f"**지연** (garim {latency['garim']}, {latency['cpu']}, {latency['python']}, "
            "단일 스레드, "
            f"UTF-8 {latency['input_bytes']:,}바이트를 `mask`에 한 번 넣는 시간)",
            _latency_table(latency),
            f"**붙잡은 글자 수** ({hold['chunk_size']}자 조각을 넣을 때마다 잼. "
            "붙잡은 글자가 없는 순간은 뺌)",
            _hold_table(hold),
            *_comparison(_load(COMPARISON)),
        ]
    )


def _comparison(compared: dict) -> list[str]:
    tools = compared["test"]["tools"]
    versions = ", ".join(f"{RIVAL_NAMES[name]} {tool['version']}" for name, tool in tools.items())
    parts = [
        f"**다른 도구와 비교** ({versions})",
        "칸의 숫자는 F1이고 괄호는 재현율/정밀도입니다. 굵은 글씨는 garim이 진 칸, "
        "`=`는 차이가 확실하지 않은 칸, 표시가 없으면 garim이 이긴 칸입니다.",
    ]
    for split, name in SPLIT_NAMES.items():
        result = compared[split]
        parts += [f"{name} {result['documents']:,}건", _comparison_table(result)]
    return [*parts, *_streaming_tables(compared)]


def _comparison_table(result: dict) -> str:
    rows = []
    for kind, name in KIND_NAMES.items():
        if kind.value in result["gold"]:
            cells = [_versus(result["tools"][tool], kind) for tool in RIVAL_NAMES]
            rows.append([name, f"{result['gold'][kind.value]:,}", *cells])
    return _table(["항목", "정답", *RIVAL_NAMES.values()], rows)


def _versus(tool: dict, kind: Kind) -> str:
    result = tool["kinds"].get(kind.value)
    if result is None:
        return "없음"
    text = f"{result['f1']:.3f} ({result['recall']:.3f}/{result['precision']:.3f})"
    return {"짐": f"**{text}**", "비김": f"{text} `=`"}.get(result.get("garim"), text)


def _streaming_tables(compared: dict) -> list[str]:
    parts = [
        "**조각으로 받을 때 새어 나간 글자** (4자씩 넣음. 정답 글자 중 원문 그대로 나간 비율)",
        "공통 항목은 네 도구가 모두 지원하는 주민번호, 전화번호, 이메일, 카드번호입니다. "
        "지원 항목은 도구마다 달라 분모도 다릅니다. "
        "`64자 겹침`은 마지막 64자를 붙잡고 앞의 64자와 함께 다시 검사하는 방식입니다.",
    ]
    for split, name in SPLIT_NAMES.items():
        parts += [name, _streaming_table(compared[split]["tools"])]
    return parts


def _streaming_table(tools: dict) -> str:
    rows = [
        [
            label,
            way,
            _leak(measured["common"]),
            _leak(measured["supported"]),
            f"{measured['first_output_median']:g}자",
        ]
        for name, label in RIVAL_NAMES.items()
        for key, way in STREAMING_WAYS.items()
        if (measured := tools[name].get(key))
    ]
    return _table(["도구", "방식", "공통 항목", "지원 항목", "첫 출력까지 받은 글자"], rows)


def _leak(leaks: dict) -> str:
    return f"{100 * leaks['rate']:.1f}% ({leaks['leaked']:,}/{leaks['gold_characters']:,})"


def _load(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text())


def _table(header: list[str], rows: list[list[str]]) -> str:
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join(f"| {' | '.join(line)} |" for line in lines)


def _rate(rate: dict) -> str:
    low, high = rate["ci95"]
    return f"{rate['value']:.3f} ({low:.3f}~{high:.3f})"


def _accuracy_table(accuracy: dict) -> str:
    rows = []
    for kind, name in KIND_NAMES.items():
        result = accuracy["kinds"][kind.value]
        target = result["target"]
        rows.append(
            [
                name,
                _rate(result["precision"]),
                _recall(result),
                f"{target['precision']:.2f} / {target['recall']:.2f}",
                "통과" if result["pass"] else "미달",
            ]
        )
    return _table(["항목", "정밀도", "재현율", "기준 (정밀도/재현율)", "판정"], rows)


def _recall(result: dict) -> str:
    if result["recall"] == result["judged_recall"]:
        return _rate(result["recall"])
    judged, overall = _rate(result["judged_recall"]), _rate(result["recall"])
    return f"단어가 앞에 온 경우 {judged}, 전체 {overall}"


def _group_table(accuracy: dict) -> str:
    rows = []
    for group, name in GROUP_NAMES.items():
        rate = accuracy["groups"][group]
        rows.append([name, f"{rate['success']}/{rate['total']}", _rate(rate)])
    return _table(["묶음", "모두 가린 건수", "재현율"], rows)


def _latency_table(latency: dict) -> str:
    rows = [
        [name, f"{result['calls']:,}", f"{result['p50_ms']:.2f}ms", f"{result['p99_ms']:.2f}ms"]
        for key, name in INPUT_NAMES.items()
        for result in [latency["inputs"][key]]
    ]
    return _table(["입력", "횟수", "p50", "p99"], rows)


def _hold_table(hold: dict) -> str:
    rows = [
        [name, f"{result['p50']}자", f"{result['p95']}자", f"{result['max']}자"]
        for key, name in ANSWER_NAMES.items()
        for result in [hold["answers"][key]]
    ]
    return _table(["입력", "p50", "p95", "최대"], rows)
