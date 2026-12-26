"""README의 예제가 적힌 대로 동작하고, 표가 저장된 측정 결과와 같다."""

import doctest
import re
from pathlib import Path

from bench.report import build_tables, replace_section

README = (Path(__file__).parent.parent / "README.md").read_text()
EXAMPLES = re.findall(r"```pycon\n(.*?)```", README, re.DOTALL)


def test_examples_run_as_written():
    assert len(EXAMPLES) >= 2
    runner = doctest.DocTestRunner()
    for index, example in enumerate(EXAMPLES):
        runner.run(doctest.DocTestParser().get_doctest(example, {}, f"README[{index}]", None, 0))
    assert runner.summarize().failed == 0


def test_tables_match_the_saved_results():
    assert replace_section(README, build_tables()) == README


def test_no_promise_of_completeness():
    for phrase in ("다 잡", "완벽", "100%", "규정을 준수", "법적으로"):
        assert phrase not in README
