"""비교 측정기의 채점. 상대 패키지 없이 돈다."""

import pytest

from bench.corpora import Document, Span
from bench.rivals import (
    f1_difference,
    stream_garim,
    stream_overlap,
    stream_pieces,
    stream_whole,
    summarize_stream,
    tally,
    total,
    verdict,
)
from garim import Masked, StreamMasker

DOCUMENT = Document("전화 010-0123-4567 끝", (Span("phone", 3, 16),), "틀")


def test_recall_needs_every_character_and_ignores_the_label():
    partly = tally([DOCUMENT], [[Span("phone", 3, 15)]])
    other_label = tally([DOCUMENT], [[Span("other", 0, 17)]])

    assert (partly["틀"]["phone"].recalled, partly["틀"]["phone"].correct) == (0, 1)
    assert (other_label["틀"]["phone"].recalled, other_label["틀"]["phone"].found) == (1, 0)


def test_wrong_label_costs_precision_of_that_label():
    counted = tally([DOCUMENT], [[Span("account", 3, 16)]])["틀"]["account"]

    assert (counted.found, counted.correct) == (1, 0)


def test_interval_decides_the_winner():
    documents = [Document(DOCUMENT.text, DOCUMENT.gold, str(index)) for index in range(20)]
    clusters = [document.cluster for document in documents]
    perfect = tally(documents, [[Span("phone", 3, 16)]] * 20)
    nothing = tally(documents, [[]] * 20)

    assert total(perfect, ["phone"]).f1 == 1
    assert verdict(f1_difference(perfect, nothing, "phone", clusters)) == "이김"
    assert verdict(f1_difference(nothing, perfect, "phone", clusters)) == "짐"
    assert verdict(f1_difference(perfect, perfect, "phone", clusters)) == "비김"


NUMBER = "010-0123-4567"


def find_number(text):
    start = text.find(NUMBER)
    return [] if start < 0 else [Span("phone", start, start + len(NUMBER))]


def leaked(document, streamed, kinds=("phone",)):
    return summarize_stream([document], streamed, kinds)["supported"]["leaked"]


def test_streaming_counts_leaked_characters_and_first_output():
    whole = stream_whole([DOCUMENT], [find_number(DOCUMENT.text)])
    pieces = stream_pieces([DOCUMENT], find_number)
    ours = stream_garim([DOCUMENT])

    assert (leaked(DOCUMENT, whole), whole.first_output) == (0, [18])
    assert (leaked(DOCUMENT, pieces), pieces.first_output) == (13, [4])
    assert (leaked(DOCUMENT, ours), ours.first_output) == (0, [4])


@pytest.mark.parametrize("before", range(0, 140, 7))
def test_overlapping_buffer_finds_a_value_anywhere(before):
    text = "가" * before + NUMBER + "나" * 100
    document = Document(text, (Span("phone", before, before + len(NUMBER)),), "틀")
    streamed = stream_overlap([document], find_number)

    assert streamed.masked == [set(range(before, before + len(NUMBER)))]
    # 64자를 넘겨 받은 첫 조각에서 나온다. 번호로 시작하면 번호가 다 지나갈 때까지 기다린다.
    assert streamed.first_output == [68 if before else 80]


def test_overlapping_buffer_leaks_a_value_seen_too_late():
    """붙잡은 글자보다 뒤에 있는 글자로만 알 수 있는 값은 이미 나간 뒤다."""
    text = NUMBER + "가" * 100 + "끝"
    document = Document(text, (Span("phone", 0, len(NUMBER)),), "틀")
    late = stream_overlap([document], lambda seen: find_number(seen) if "끝" in seen else [])

    assert leaked(document, late) == len(NUMBER)


def test_streaming_counts_common_and_supported_kinds_apart():
    text = "여권 M00000001 전화 " + NUMBER
    gold = (Span("passport", 3, 12), Span("phone", 16, 29))
    nothing = stream_whole([Document(text, gold, "틀")], [[]])
    summary = summarize_stream([Document(text, gold, "틀")], nothing, {"passport", "phone"})

    assert summary["common"] == {"leaked": 13, "gold_characters": 13, "rate": 1}
    assert summary["supported"] == {"leaked": 22, "gold_characters": 22, "rate": 1}


def test_unsupported_kinds_are_not_counted_as_leaks():
    summary = summarize_stream([DOCUMENT], stream_whole([DOCUMENT], [[]]), {"email"})

    assert summary["supported"]["gold_characters"] == 0


def test_garim_leaks_are_counted_from_what_it_released(monkeypatch):
    class Leaky(StreamMasker):
        def feed(self, chunk):
            result = super().feed(chunk)
            return Masked(result.text, ())

    monkeypatch.setattr("bench.rivals.StreamMasker", Leaky)
    with pytest.raises(AssertionError, match="맞지 않습니다"):
        stream_garim([DOCUMENT])


def test_corpus_with_a_different_hash_is_rejected(tmp_path, monkeypatch):
    from bench import corpora

    monkeypatch.setattr(corpora, "CACHE", tmp_path)
    (tmp_path / "dev.jsonl").write_text("{}")
    with pytest.raises(RuntimeError, match="해시"):
        corpora.load("dev")
