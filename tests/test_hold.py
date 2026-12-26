from bench.hold import held_sizes, load_answers, summarize
from garim import scan


def test_plain_korean_holds_nothing():
    assert held_sizes("안녕하세요. 요청하신 내용을 정리했습니다.") == []


def test_only_moments_with_held_text_are_counted():
    # 4자씩 넣는다. "번호는 " 뒤로 번호가 끝날 때까지 붙잡고 있다.
    assert held_sizes("번호는 010-0000-0000입니다") == [4, 8, 12]


def test_summary_uses_nearest_rank():
    result = summarize([list(range(1, 101)), []])

    assert result == {"answers": 2, "held_moments": 100, "p50": 50, "p95": 95, "max": 100}


def test_answers_cover_both_languages_with_and_without_values():
    for name in ("korean", "mixed"):
        answers = load_answers(name)
        found = [bool(scan(answer)) for answer in answers]
        assert len(answers) >= 10
        assert 0.2 <= sum(found) / len(found) <= 0.6
        assert not any(
            "{" + slot + "}" in answer for answer in answers for slot in ("phone", "rrn")
        )
