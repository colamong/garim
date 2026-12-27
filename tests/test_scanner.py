import random
from datetime import date

import pytest

import garim.scanner
from garim import Finding, Kind, Masked, Policy, StreamClosed, StreamMasker, mask, scan
from garim.detectors.base import NO, WAIT, CharacterTail, Hit, Open

POLICY = Policy(rrn_reform_date=date(2095, 10, 5))
RRN = "900101-3000001"
TAIL = frozenset("abc")
EMPTY = Masked("", ())


class FakeDetector:
    """정해 준 함수로 답하는 검출기. 받은 창을 모두 적어 둔다."""

    def __init__(self, kind, first, answer):
        self.kind = kind
        self.first = frozenset(first)
        self.windows = []
        self._answer = answer

    def match(self, window, policy):
        self.windows.append(window)
        return self._answer(window)


@pytest.fixture
def use_detectors(monkeypatch):
    def use(*detectors):
        monkeypatch.setattr(garim.scanner, "DETECTORS", detectors)

    return use


def run(chunks, policy=POLICY):
    masker = StreamMasker(policy)
    outputs = [masker.feed(chunk) for chunk in chunks] + [masker.finish()]
    return Masked(
        "".join(output.text for output in outputs),
        tuple(finding for output in outputs for finding in output.findings),
    )


def test_number_split_across_chunks():
    masker = StreamMasker(POLICY)

    first = masker.feed("번호는 900101-30")
    second = masker.feed("00001입니다")

    assert first == Masked("번호는 ", ())
    assert first.text + second.text == "번호는 [주민번호]입니다"
    assert second.findings == (Finding(Kind.RRN, 4, 18, 80, "rrn"),)


def test_plain_korean_is_released_immediately():
    masker = StreamMasker(POLICY)

    assert masker.feed("안녕하세요").text == "안녕하세요"
    assert masker.held == 0


def test_impossible_candidate_is_released_before_it_ends():
    # 이메일은 영문·숫자를, 계좌는 숫자를 끝날 때까지 후보로 본다.
    masker = StreamMasker(Policy(kinds=frozenset(Kind) - {Kind.EMAIL, Kind.ACCOUNT}))

    assert masker.feed("8099").text == "8099"
    assert masker.held == 0


def test_number_at_the_end_is_held_until_finish():
    masker = StreamMasker(POLICY)

    assert masker.feed(RRN) == EMPTY
    assert masker.held == len(RRN)
    assert masker.finish().text == "[주민번호]"
    assert masker.held == 0


def test_incomplete_candidate_is_released_on_finish():
    assert run(["900101-30"]) == Masked("900101-30", ())


def test_abort_discards_held_text_and_closes():
    masker = StreamMasker(POLICY)
    masker.feed(RRN)

    assert masker.abort() is None
    assert masker.held == 0
    with pytest.raises(StreamClosed):
        masker.feed("a")
    with pytest.raises(StreamClosed):
        masker.finish()


def test_abort_is_safe_after_the_stream_ended():
    masker = StreamMasker(POLICY)
    masker.finish()

    masker.abort()
    masker.abort()


def test_empty_chunk_returns_empty_result():
    masker = StreamMasker(POLICY)

    assert masker.feed("") == EMPTY
    masker.feed("900101")
    assert masker.feed("") == EMPTY
    assert masker.held == 6


def test_finish_twice_and_feed_after_finish():
    masker = StreamMasker(POLICY)
    assert masker.finish() == EMPTY

    with pytest.raises(StreamClosed):
        masker.finish()
    with pytest.raises(StreamClosed):
        masker.feed("")


def test_detector_error_closes_the_stream(use_detectors):
    def fail(window):
        raise LookupError("boom")

    use_detectors(FakeDetector(Kind.RRN, "9", fail))
    masker = StreamMasker(POLICY)

    with pytest.raises(LookupError):
        masker.feed(f"번호 {RRN}")
    assert masker.held == 0
    with pytest.raises(StreamClosed) as closed:
        masker.finish()
    assert RRN not in str(closed.value)
    assert closed.value.__context__ is None


@pytest.mark.parametrize("value", [RRN.encode(), None, 9001013000001])
def test_non_string_input_is_rejected_without_leaking_it(value):
    masker = StreamMasker(POLICY)

    for call in (masker.feed, mask, scan):
        with pytest.raises(TypeError) as error:
            call(value)
        assert "900101" not in str(error.value)
    assert masker.feed("계속 쓸 수 있음").text == "계속 쓸 수 있음"


def test_offsets_point_at_the_original_text():
    text = f"가😀 {RRN}, 그리고 ９００１０１－３０００００１ 끝"
    values = [RRN, "９００１０１－３０００００１"]

    for chunks in ([text], list(text), [text[:9], text[9:30], text[30:]]):
        result = run(chunks)
        assert [text[f.start : f.end] for f in result.findings] == values
        assert result.text == "가😀 [주민번호], 그리고 [주민번호] 끝"
    assert scan(text, POLICY) == mask(text, POLICY).findings


def test_skipping_by_first_character_changes_nothing(use_detectors):
    """시작 글자로 건너뛰지 않고 모든 위치를 보는 느린 방식과 결과가 같다."""
    rng = random.Random(2)
    texts = [
        "".join(rng.choice([RRN, "900101", "-", " ", "3000001", "가", "A", "."]) for _ in range(12))
        for _ in range(500)
    ]
    fast = [mask(text, POLICY) for text in texts]

    real = garim.scanner.DETECTORS
    every_character = "".join(texts)
    slow = [
        FakeDetector(d.kind, every_character, lambda w, match=d.match: match(w, POLICY))
        for d in real
    ]
    use_detectors(*slow)

    assert [mask(text, POLICY) for text in texts] == fast
    assert any(result.findings for result in fast)


# --- 스캐너와 검출기 사이의 약속 ---


def test_window_shows_32_left_and_64_right(use_detectors):
    detector = FakeDetector(Kind.RRN, "#", lambda window: NO)
    use_detectors(detector)
    text = "ａ" * 40 + "#" + "b" * 100

    mask(text, POLICY)

    (window,) = detector.windows
    assert window.left == "a" * 32
    assert window.text == "#" + "b" * 63
    assert not window.at_end


def test_at_end_is_true_only_on_finish(use_detectors):
    detector = FakeDetector(Kind.RRN, "#", lambda window: NO if window.at_end else WAIT)
    use_detectors(detector)

    assert run(["a#b", "c"]).text == "a#bc"

    assert [(w.left, w.text, w.at_end) for w in detector.windows] == [
        ("a", "#b", False),
        ("a", "#bc", False),
        ("a", "#bc", True),
    ]


def test_earlier_kind_waiting_blocks_later_hit(use_detectors):
    waiting = FakeDetector(Kind.EMAIL, "#", lambda w: NO if w.at_end else WAIT)
    hitting = FakeDetector(Kind.RRN, "#", lambda w: Hit(1, 90, "rrn"))
    use_detectors(waiting, hitting)
    masker = StreamMasker(POLICY)

    assert masker.feed("#") == EMPTY
    assert masker.finish().text == "[주민번호]"


def test_candidate_below_threshold_does_not_block_others(use_detectors):
    weak = FakeDetector(Kind.EMAIL, "#", lambda w: Hit(3, 49, "weak"))
    weak_open = FakeDetector(
        Kind.RRN, "#", lambda w: Open(1, 49, "weak", CharacterTail(frozenset("abc")))
    )
    strong = FakeDetector(Kind.PHONE, "#", lambda w: Hit(1, 50, "phone.mobile"))
    use_detectors(weak, weak_open, strong)

    assert mask("#ab", POLICY) == Masked(
        "[전화번호]ab", (Finding(Kind.PHONE, 0, 1, 50, "phone.mobile"),)
    )


def test_previous_kind_and_gap(use_detectors):
    def answer(window):
        if window.text.startswith("#a"):
            return Hit(2, 90, "rrn")
        return WAIT if window.text == "#" and not window.at_end else NO

    detector = FakeDetector(Kind.RRN, "#!", answer)
    use_detectors(detector)

    for chunks in (["!#a,,!"], list("!#a,,!")):
        detector.windows.clear()
        run(chunks)
        first, last = detector.windows[0], detector.windows[-1]
        assert (first.prev_kind, first.prev_gap) == (None, None)
        assert (last.prev_kind, last.prev_gap) == (Kind.RRN, 2)


# --- 접두 확정: 64자보다 긴 값 ---


def open_detector(tail):
    def answer(window):
        if window.text.startswith("#ab"):
            return Open(3, 90, "long", CharacterTail(tail))
        return NO if window.at_end or len(window.text) >= 3 else WAIT

    return FakeDetector(Kind.SECRET, "#", answer)


def test_open_value_is_labelled_at_once_and_reported_when_it_ends(use_detectors):
    use_detectors(open_detector(TAIL))
    masker = StreamMasker(POLICY)

    assert masker.feed("x#ab") == Masked("x[비밀값]", ())
    assert masker.feed("c" * 1000) == EMPTY
    assert masker.held == 0
    assert masker.feed("a.") == Masked(".", (Finding(Kind.SECRET, 1, 1005, 90, "long"),))


def test_open_value_ends_at_finish(use_detectors):
    use_detectors(open_detector(TAIL))
    masker = StreamMasker(POLICY)
    masker.feed("#abc")

    assert masker.finish() == Masked("", (Finding(Kind.SECRET, 0, 4, 90, "long"),))


@pytest.mark.parametrize(
    ("text", "end", "expected"),
    [
        ("#abc.", 4, "[비밀값]."),
        ("#abc. 끝", 4, "[비밀값]. 끝"),
        ("#abc.a.b", 8, "[비밀값]"),
        ("#abc..", 4, "[비밀값].."),
        ("#ab.a..b", 5, "[비밀값]..b"),
        ("#ab", 3, "[비밀값]"),
    ],
)
def test_dot_inside_and_after_open_value(use_detectors, text, end, expected):
    use_detectors(open_detector(TAIL | {"."}))

    for chunks in ([text], list(text)):
        assert run(chunks) == Masked(expected, (Finding(Kind.SECRET, 0, end, 90, "long"),))


def test_trailing_dot_of_open_value_is_held(use_detectors):
    use_detectors(open_detector(TAIL | {"."}))
    masker = StreamMasker(POLICY)

    assert masker.feed("#abc.").text == "[비밀값]"
    assert masker.held == 1


def test_left_context_after_open_value_is_the_original_text(use_detectors):
    probe = FakeDetector(Kind.RRN, "!", lambda window: NO)
    use_detectors(open_detector(TAIL), probe)

    for chunks in (["#ab" + "c" * 50 + "!"], ["#ab", *("c" * 50), "!"]):
        probe.windows.clear()
        run(chunks)
        assert probe.windows[-1].left == "c" * 32
        assert probe.windows[-1].prev_gap == 0


@pytest.mark.parametrize("value", ["주민번호 900101-3000000", "user@example.com"])
def test_finished_stream_keeps_no_original_text(value):
    masker = StreamMasker()
    masker.feed(value)
    masker.finish()

    state = repr(vars(masker))
    assert "900101" not in state
    assert "user" not in state
