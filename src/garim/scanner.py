"""스트림 스캐너. 더 길어질 수 있는 후보만 붙잡고 나머지는 바로 내보낸다."""

import re
from dataclasses import dataclass

from garim.chars import normalize
from garim.detectors import DETECTORS
from garim.detectors.base import LEFT_CONTEXT, NO, WAIT, WINDOW, Hit, Open, Undecided, Window
from garim.model import Finding, Kind, Masked, Policy, StreamClosed
from garim.render import render


@dataclass(frozen=True, slots=True)
class _OpenValue:
    """접두 확정 뒤 아직 끝나지 않은 값."""

    kind: Kind
    start: int
    answer: Open


class StreamMasker:
    """스트림 하나를 가린다. 조각을 어떻게 나눠 넣어도 결과가 같다."""

    def __init__(self, policy: Policy = Policy()) -> None:
        self._policy = policy
        self._detectors = tuple(d for d in DETECTORS if d.kind in policy.kinds)
        self._starts = _any_of(frozenset().union(*(d.first for d in self._detectors)))
        self._left = ""  # 붙잡은 글자 바로 앞의 원문. 글자 바꾸기가 끝난 상태
        self._held = ""  # 아직 내보내지 않은 원문
        self._offset = 0  # 붙잡은 글자의 원문 위치
        self._open: _OpenValue | None = None
        self._prev_kind: Kind | None = None
        self._prev_end = 0
        self._closed = False

    @property
    def held(self) -> int:
        """붙잡고 있는 글자 수."""
        return len(self._held)

    def feed(self, chunk: str) -> Masked:
        """조각을 넣고, 확정된 텍스트와 그사이 끝난 검출 결과를 받는다."""
        self._require_usable()
        if not isinstance(chunk, str):
            raise TypeError(f"text must be str, not {type(chunk).__name__}")
        return self._advance(chunk, final=False)

    def finish(self) -> Masked:
        """붙잡은 글자를 텍스트 끝으로 보고 판정해 내보낸다."""
        self._require_usable()
        result = self._advance("", final=True)
        self._close()
        return result

    def abort(self) -> None:
        """붙잡은 글자를 버리고 닫는다. 여러 번 불러도 된다."""
        self._close()

    def _close(self) -> None:
        """닫은 객체에 원문이 남지 않게 비운다."""
        self._closed = True
        self._left = self._held = ""
        self._open = None

    def _require_usable(self) -> None:
        if self._closed:
            raise StreamClosed("stream is already finished, aborted, or failed")

    def _advance(self, chunk: str, *, final: bool) -> Masked:
        try:
            return self._scan(self._held + chunk, final)
        except BaseException:
            self.abort()
            raise

    def _scan(self, raw: str, final: bool) -> Masked:
        shift = len(self._left)  # text 위치 - raw 위치
        text = self._left + normalize(raw)
        base = self._offset - shift  # 원문 위치 - text 위치
        output: list[str] = []
        findings: list[Finding] = []
        pos = released = shift

        while True:
            if self._open is not None:
                pos, ended = _skip_tail(text, pos, self._open.answer.tail, final)
                released = pos
                if not ended:
                    break
                findings.append(self._close_open_value(base + pos))
            start = self._starts.search(text, pos)
            if start is None:
                pos = len(text)
                break
            pos = start.start()
            kind, answer = self._decide(text, pos, base, final)
            if answer is WAIT:
                break
            if isinstance(answer, Undecided):
                pos += 1
                continue
            pos_end = pos + answer.length
            action = self._policy.actions[kind]
            output.append(raw[released - shift : pos - shift])
            output.append(render(kind, action, answer.rule, text[pos:pos_end]))
            if isinstance(answer, Open):
                self._open = _OpenValue(kind, base + pos, answer)
            if isinstance(answer, Hit):
                findings.append(
                    Finding(kind, base + pos, base + pos_end, answer.score, answer.rule)
                )
                self._prev_kind, self._prev_end = kind, base + pos_end
            pos = released = pos_end

        output.append(raw[released - shift : pos - shift])
        self._held = raw[pos - shift :]
        self._left = text[max(0, pos - LEFT_CONTEXT) : pos]
        self._offset = base + pos
        return Masked("".join(output), tuple(findings))

    def _decide(
        self, text: str, pos: int, base: int, final: bool
    ) -> tuple[Kind, Hit | Open] | tuple[None, Undecided]:
        """항목 순서대로 물어 처음 나온 답을 고른다. 앞 순서가 기다리면 함께 기다린다."""
        end = pos + WINDOW
        window = Window(
            left=text[max(0, pos - LEFT_CONTEXT) : pos],
            text=text[pos:end],
            at_end=final and end >= len(text),
            prev_kind=self._prev_kind,
            prev_gap=None if self._prev_kind is None else base + pos - self._prev_end,
        )
        first = text[pos]
        for detector in self._detectors:
            if first not in detector.first:
                continue
            answer = detector.match(window, self._policy)
            if answer is WAIT:
                return None, WAIT
            if answer is NO or answer.score < self._policy.thresholds[detector.kind]:
                continue
            return detector.kind, answer
        return None, NO

    def _close_open_value(self, end: int) -> Finding:
        value = self._open
        self._open = None
        self._prev_kind, self._prev_end = value.kind, end
        return Finding(value.kind, value.start, end, value.answer.score, value.answer.rule)


def mask(text: str, policy: Policy = Policy()) -> Masked:
    """텍스트 전체를 가린다. 조각이 하나인 스트림과 같다."""
    masker = StreamMasker(policy)
    fed, rest = masker.feed(text), masker.finish()
    return Masked(fed.text + rest.text, fed.findings + rest.findings)


def scan(text: str, policy: Policy = Policy()) -> tuple[Finding, ...]:
    """검출 결과만 돌려준다."""
    return mask(text, policy).findings


def _any_of(characters: frozenset[str]) -> re.Pattern[str]:
    if not characters:
        return re.compile(r"(?!)")
    return re.compile(f"[{re.escape(''.join(sorted(characters)))}]")


def _skip_tail(text: str, pos: int, tail: frozenset[str], final: bool) -> tuple[int, bool]:
    """값에 이어지는 글자를 건너뛴 위치와, 값이 끝났는지를 돌려준다."""
    run = re.compile(f"{_any_of(tail - {'.'}).pattern}*+")
    while True:
        pos = run.match(text, pos).end()
        if pos == len(text):
            return pos, final
        if text[pos] != "." or "." not in tail:
            return pos, True
        if pos + 1 == len(text):
            return pos, final
        if not run.match(text, pos + 1).group():
            return pos, True
        pos += 1
