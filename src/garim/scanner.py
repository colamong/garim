"""스트림 스캐너. 더 길어질 수 있는 후보만 붙잡고 나머지는 바로 내보낸다."""

import re
from dataclasses import dataclass
from functools import lru_cache

from garim.chars import Normalizer
from garim.detectors import DETECTORS
from garim.detectors.base import (
    LEFT_CONTEXT,
    NO,
    WAIT,
    WINDOW,
    Detector,
    Hit,
    Open,
    Tail,
    Undecided,
    Window,
)
from garim.model import Finding, Kind, Masked, Policy, StreamClosed
from garim.render import render

# 큰 조각은 이만큼씩 나눠 본다. 조각의 크기만큼 메모리를 더 쓰지 않는다.
_BLOCK = 16_384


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
        detectors = tuple(d for d in DETECTORS if d.kind in policy.kinds)
        self._detectors, self._starts = _index_by_first(detectors)
        self._normalizer = Normalizer()
        self._left = ""  # 붙잡은 글자 바로 앞의 원문. 글자 바꾸기가 끝난 상태
        self._held = ""  # 아직 내보내지 않은 원문
        self._held_plain = ""  # 붙잡은 글자에 글자 바꾸기를 한 것
        self._offset = 0  # 붙잡은 글자의 원문 위치
        self._open: _OpenValue | None = None
        self._prev_kind: Kind | None = None
        self._prev_tail: Tail | None = None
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
        self._left = self._held = self._held_plain = ""
        self._normalizer.clear()
        self._open = None

    def _require_usable(self) -> None:
        if self._closed:
            raise StreamClosed("stream is already finished, aborted, or failed")

    def _advance(self, chunk: str, *, final: bool) -> Masked:
        try:
            blocks = [
                self._scan(chunk[start : start + _BLOCK], final=False)
                for start in range(0, len(chunk), _BLOCK)
            ]
            if final:
                blocks.append(self._scan("", final=True))
        except BaseException:
            self.abort()
            raise
        findings = tuple(finding for block in blocks for finding in block.findings)
        return Masked("".join(block.text for block in blocks), findings)

    def _scan(self, chunk: str, *, final: bool) -> Masked:
        raw = self._held + chunk
        plain = self._held_plain + self._normalizer.feed(chunk)
        shift = len(self._left)  # text 위치 - raw 위치
        text = self._left + plain
        base = self._offset - shift  # 원문 위치 - text 위치
        output: list[str] = []
        findings: list[Finding] = []
        pos = released = shift

        while True:
            if self._open is not None:
                pos, ended = self._open.answer.tail.skip(text, pos, final)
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
                self._remember(findings[-1], None)
            pos = released = pos_end

        output.append(raw[released - shift : pos - shift])
        self._held = raw[pos - shift :]
        self._held_plain = text[pos:]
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
            prev_tail=self._prev_tail,
            prev_gap=None if self._prev_kind is None else base + pos - self._prev_end,
        )
        for detector in self._detectors[text[pos]]:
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
        finding = Finding(value.kind, value.start, end, value.answer.score, value.answer.rule)
        self._remember(finding, value.answer.tail)
        return finding

    def _remember(self, finding: Finding, tail: Tail | None) -> None:
        self._prev_kind, self._prev_tail = finding.kind, tail
        self._prev_end = finding.end


def mask(text: str, policy: Policy = Policy()) -> Masked:
    """텍스트 전체를 가린다. 조각이 하나인 스트림과 같다."""
    masker = StreamMasker(policy)
    fed, rest = masker.feed(text), masker.finish()
    return Masked(fed.text + rest.text, fed.findings + rest.findings)


def scan(text: str, policy: Policy = Policy()) -> tuple[Finding, ...]:
    """검출 결과만 돌려준다."""
    return mask(text, policy).findings


@lru_cache
def _index_by_first(
    detectors: tuple[Detector, ...],
) -> tuple[dict[str, tuple[Detector, ...]], re.Pattern[str]]:
    """첫 글자마다 물어볼 검출기와, 그런 첫 글자를 찾는 정규식."""
    characters = sorted(frozenset().union(*(d.first for d in detectors)))
    by_first = {ch: tuple(d for d in detectors if ch in d.first) for ch in characters}
    starts = f"[{re.escape(''.join(characters))}]" if characters else r"(?!)"
    return by_first, re.compile(starts)
