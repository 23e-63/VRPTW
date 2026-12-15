"""Regression tests for the exact benchmark's chart semantics."""

import pytest

from vrptw.analysis.exact_figures import SCALES, _convergence, _gap_matrix
from vrptw.analysis.exact_progress import ALGORITHMS, relative_gap

NAMES = [f"example{i}" for i in range(1, 10)]


def test_stress_gap_uses_proven_reference_and_preserves_unknown():
    row = dict(optimum="187", status="UNKNOWN", objective_int="", routes="null")
    assert relative_gap(row, 187) is None
    feasible = dict(row, status="FEASIBLE", objective_int="191")
    assert relative_gap(feasible, 187) == pytest.approx(400 / 187)
    assert relative_gap(dict(feasible, objective_int="187"), 187) == 0
    with pytest.raises(ValueError):
        relative_gap(dict(feasible, status="OPTIMAL"), 187)
    with pytest.raises(ValueError):
        relative_gap(feasible, 191)
    with pytest.raises(ValueError):
        relative_gap(dict(row, objective_int="187"), 187)


def test_no_trace_extrapolation_and_no_missing_as_zero():
    plt = pytest.importorskip("matplotlib.pyplot")
    curves = {}
    gaps = {}
    for n in SCALES:
        curves[n, "example1", 0, "exact_dp"] = [(0.002, 61), (0.004, 59)]
        curves[n, "example1", 0, "exact_cpsat"] = [(0.003, 59)]
        for name in NAMES:
            for alg in ALGORITHMS:
                gaps[n, name, alg] = (None, "UNKNOWN")
    gaps[10, "example2", "exact_cpsat"] = (0.0, "OPTIMAL")
    gaps[10, "example3", "exact_cpsat"] = (0.0, "FEASIBLE")
    gaps[25, "example1", "exact_dp"] = (400 / 187, "FEASIBLE")
    progress = _convergence(plt, curves)
    matrix = _gap_matrix(plt, gaps)
    try:
        for ax in progress.axes:
            dp, cp = ax.lines[-2:]
            assert dp.get_drawstyle() == "steps-post"
            assert list(dp.get_xdata()) == [2, 4]
            assert list(dp.get_ydata()) == [61, 59]
            assert list(cp.get_xdata()) == [3]
        labels = [t.get_text() for t in matrix.axes[0].texts]
        assert labels.count("—") == 69
        assert labels.count("0*") == labels.count("0") == labels.count("2.14") == 1
    finally:
        plt.close(progress)
        plt.close(matrix)
