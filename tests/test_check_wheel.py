import zipfile

import pytest

from bench.check_wheel import run_examples, unexpected_files


def _wheel(path, names):
    with zipfile.ZipFile(path, "w") as archive:
        for name in names:
            archive.writestr(name, "")
    return path


def test_only_the_package_and_its_metadata_are_allowed(tmp_path):
    good = ["garim/__init__.py", "garim-0.1.0.dist-info/METADATA"]
    wheel = _wheel(tmp_path / "a.whl", [*good, "bench/latency.py", "tests/fakes.py"])

    assert unexpected_files(wheel) == ["bench/latency.py", "tests/fakes.py"]
    assert unexpected_files(_wheel(tmp_path / "b.whl", good)) == []


def test_examples_report_failures():
    assert run_examples("```pycon\n>>> 1 + 1\n2\n```\n") == (1, 0)
    assert run_examples("```pycon\n>>> 1 + 1\n3\n```\n") == (1, 1)


def test_missing_examples_are_an_error():
    with pytest.raises(ValueError):
        run_examples("예제 없음")
