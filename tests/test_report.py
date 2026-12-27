import json

import pytest

from bench.report import (
    COMPARISON,
    END,
    RESULTS,
    START,
    STREAMING_WAYS,
    build_tables,
    replace_section,
)


def test_only_the_marked_section_changes():
    text = f"앞\n{START}\n옛 표\n{END}\n뒤\n"

    assert replace_section(text, "새 표") == f"앞\n{START}\n새 표\n{END}\n뒤\n"


def test_running_twice_gives_the_same_text():
    once = replace_section(f"앞\n{START}\n{END}\n뒤\n", build_tables())

    assert replace_section(once, build_tables()) == once


@pytest.mark.parametrize("text", ["표시 없음", START, END, f"{END}\n{START}"])
def test_missing_markers_are_an_error(text):
    with pytest.raises(ValueError):
        replace_section(text, "표")


def test_tables_show_every_kind():
    tables = build_tables()

    for name in ("비밀값", "이메일", "주민", "카드", "전화", "계좌", "사설 IP", "p99", "p95"):
        assert name in tables


def test_comparison_marks_lost_and_tied_cells():
    compared = json.loads((RESULTS / f"{COMPARISON}.json").read_text())
    tables = build_tables()

    outcomes = [
        kind["garim"]
        for split in compared.values()
        for tool in split["tools"].values()
        for kind in tool["kinds"].values()
        if "garim" in kind
    ]
    assert tables.count(") `=`") == outcomes.count("비김")
    assert tables.count(")** |") == outcomes.count("짐")


def test_streaming_rows_show_both_denominators():
    compared = json.loads((RESULTS / f"{COMPARISON}.json").read_text())
    tables = build_tables()

    for split in compared.values():
        for tool in split["tools"].values():
            for way in STREAMING_WAYS:
                for leaks in (tool[way]["common"], tool[way]["supported"]) if way in tool else ():
                    assert f"({leaks['leaked']:,}/{leaks['gold_characters']:,})" in tables


def test_account_row_shows_the_recall_it_is_judged_on():
    row = next(line for line in build_tables().splitlines() if line.startswith("| 계좌번호 "))

    assert "단어가 앞에 온 경우" in row
    assert "전체" in row
