"""비교 측정기의 채점. 상대 패키지 없이 돈다."""

import pytest

from bench.corpora import Document, Span
from bench.rivals import (
    f1_difference,
    stream_garim,
    stream_pieces,
    stream_whole,
    tally,
    total,
    verdict,
)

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


def test_streaming_counts_leaked_characters_and_first_output():
    def find(text):
        start = text.find("010-0123-4567")
        return [] if start < 0 else [Span("phone", start, start + 13)]

    found = [find(DOCUMENT.text)]
    whole = stream_whole([DOCUMENT], found, {"phone"})
    pieces = stream_pieces([DOCUMENT], find, {"phone"})
    ours = stream_garim([DOCUMENT], found, {"phone"})

    assert (whole.leaked, whole.first_output) == (0, [18])
    assert (pieces.leaked, pieces.gold_characters, pieces.first_output) == (13, 13, [4])
    assert ours.leaked == 0
    assert ours.first_output == [4]


def test_unsupported_kinds_are_not_counted_as_leaks():
    assert stream_whole([DOCUMENT], [[]], {"email"}).gold_characters == 0


def test_corpus_with_a_different_hash_is_rejected(tmp_path, monkeypatch):
    from bench import corpora

    monkeypatch.setattr(corpora, "CACHE", tmp_path)
    (tmp_path / "dev.jsonl").write_text("{}")
    with pytest.raises(RuntimeError, match="해시"):
        corpora.load("dev")
