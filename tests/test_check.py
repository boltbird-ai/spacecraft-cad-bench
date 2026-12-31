"""One good bracket passes; each broken one fails exactly the checks it should."""

from pathlib import Path

import pytest
from reference_a29 import build

from bracketcheck.check import check

PROBLEM = Path(__file__).parents[1] / "dataset/cases/A29/problem.json"
BREAKS = {
    None: set(),
    "thread": {"installable"},
    "hole": {"interfaces", "installable", "wall", "strength", "buckling", "frequency"},
    "blocked": {"installable"},
    "weak": {"strength"},
    "wall": {"wall"},
    "keep_outs": {"keep_outs", "installable"},  # the extra millimetre is also in the bolt's way,
}


@pytest.mark.parametrize("fault", BREAKS)
def test_fault(fault, tmp_path):
    build(tmp_path / "d.step", fault)
    report = check(PROBLEM, tmp_path / "d.step")
    failed = {k for k, ok in report["checks"].items() if not ok}
    assert failed == BREAKS[fault], report["messages"]
    assert report["passed"] == (fault is None)


def test_two_parts(tmp_path):
    build(tmp_path / "d.step", "two_parts")
    report = check(PROBLEM, tmp_path / "d.step")
    assert not any(report["checks"].values())
    assert "separate" in report["messages"][0]


def test_unreadable(tmp_path):
    (tmp_path / "d.step").write_text("not a step file")
    assert not check(PROBLEM, tmp_path / "d.step")["passed"]
