import subprocess
import sys
from pathlib import Path

import pytest

from bench.compare import compare, measure_source, slower_inputs

ROOT = Path(__file__).parent.parent


def test_median_ignores_one_noisy_round():
    base = [{"typical": 1.0}, {"typical": 1.0}, {"typical": 1.0}]
    head = [{"typical": 1.1}, {"typical": 9.0}, {"typical": 1.1}]

    assert compare(base, head) == {"typical": 1.1}


@pytest.mark.parametrize(("ratio", "expected"), [(1.2, []), (1.21, ["typical"]), (0.5, [])])
def test_fails_only_above_twenty_percent(ratio, expected):
    assert slower_inputs({"typical": ratio, "alnum": 1.0}) == expected


def test_measures_the_given_source_not_the_installed_one(tmp_path):
    package = tmp_path / "garim"
    package.mkdir()
    (package / "__init__.py").write_text("raise SystemExit('다른 소스')\n")

    with pytest.raises(subprocess.CalledProcessError):
        measure_source(tmp_path, calls=1)

    assert measure_source(ROOT / "src", calls=1).keys() == {"typical", "alnum", "number_like"}


def test_refuses_a_folder_without_the_package(tmp_path):
    with pytest.raises(FileNotFoundError):
        measure_source(tmp_path, calls=1)


def test_command_compares_two_sources():
    command = [sys.executable, "-m", "bench.compare", str(ROOT / "src"), "--rounds", "1"]
    result = subprocess.run([*command, "--calls", "1"], cwd=ROOT, capture_output=True, text=True)

    assert "typical" in result.stdout
    assert result.returncode in (0, 1)
