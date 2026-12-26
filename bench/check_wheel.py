"""배포할 wheel을 확인한다. wheel만 설치한 환경에서 파일로 직접 실행한다.

`uv run --isolated --no-project --with dist/<wheel> python bench/check_wheel.py dist/<wheel>`
"""

import doctest
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOWED = re.compile(r"garim(-[^/]+\.dist-info)?/")
EXAMPLE = re.compile(r"```pycon\n(.*?)```", re.DOTALL)


def unexpected_files(wheel: Path) -> list[str]:
    with zipfile.ZipFile(wheel) as archive:
        return [name for name in archive.namelist() if not ALLOWED.match(name)]


def run_examples(readme: str) -> tuple[int, int]:
    """README 예제를 하나씩 따로 돌리고 (예제 수, 실패 수)를 돌려준다."""
    examples = EXAMPLE.findall(readme)
    if not examples:
        raise ValueError("README에 pycon 예제가 없습니다")
    runner = doctest.DocTestRunner()
    for index, example in enumerate(examples):
        runner.run(doctest.DocTestParser().get_doctest(example, {}, f"README[{index}]", None, 0))
    return len(examples), runner.summarize().failed


def main() -> int:
    import garim

    if Path(garim.__file__).is_relative_to(ROOT / "src"):
        print("wheel이 아니라 저장소의 소스를 불러왔습니다")
        return 1
    unexpected = unexpected_files(Path(sys.argv[1]))
    count, failed = run_examples((ROOT / "README.md").read_text(encoding="utf-8"))
    print(f"예제 {count}개 중 실패 {failed}개, 예상 밖 파일 {unexpected}")
    return 1 if failed or unexpected else 0


if __name__ == "__main__":
    sys.exit(main())
