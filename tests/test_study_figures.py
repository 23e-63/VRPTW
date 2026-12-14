"""Test the plotted evidence, including censoring, without reproducing timed runs."""

from __future__ import annotations

import pytest

from vrptw.analysis.study_figures import SCALES, WIDTH_MM, gap_comparison, solved_by_time


def observations():
    return [
        dict(
            instance_id=f"R1G3TEST{n:03d}{i:03d}A01",
            scale=n,
            routes_status="OPTIMAL",
            routes_solve_time_sec=0.001 * i,
            cp_status="OPTIMAL" if n <= 25 else "FEASIBLE",
            cp_solve_time_sec=1.0 if n <= 25 else 30.0,
            budget_sec=30,
            optimum=90,
            cp_objective_int=90 if n <= 25 else 100,
            cp_best_bound_int=90 if n <= 25 else 80,
            cp_clock_alert=i == 7 and n == 100,
        )
        for n in SCALES
        for i in range(1, 21)
    ]


def test_scales_and_proofs_at_deadline():
    plt = pytest.importorskip("matplotlib.pyplot")
    fig = solved_by_time(plt, observations())
    try:
        assert fig.get_figwidth() * 25.4 == pytest.approx(WIDTH_MM)
        assert len({a.get_xlim() for a in fig.axes}) == 1
        for n, ax in zip(SCALES, fig.axes, strict=True):
            assert ax.get_xscale() == "log"
            traces = {ln.get_label(): ln for ln in ax.lines if ln.get_label() in ("IR", "CP-SAT")}
            for name in ("IR", "CP-SAT"):
                ln = traces[name]
                assert ln.get_drawstyle() == "steps-post"
                assert ln.get_ydata()[0] == 0
                assert ln.get_xdata()[-1] == 30
                assert ln.get_ydata()[-1] == (20 if name == "IR" or n <= 25 else 0)
    finally:
        plt.close(fig)


def test_refuse_nonpositive_log_time():
    plt = pytest.importorskip("matplotlib.pyplot")
    rows = observations()
    rows[0]["routes_solve_time_sec"] = 0
    with pytest.raises(ValueError, match="Nonpositive"):
        solved_by_time(plt, rows)


def test_gap_endpoints_use_the_same_denominator():
    plt = pytest.importorskip("matplotlib.pyplot")
    rows = observations()
    rows.reverse()
    fig = gap_comparison(plt, rows)
    try:
        assert len({a.get_ylim() for a in fig.axes}) == 1
        for ax in fig.axes:
            segments = ax.collections[0].get_segments()
            assert len(segments) == 20
            for index, pair in enumerate(segments, 1):
                assert pair.tolist() == [[index, 10.0], [index, 20.0]]
        assert not len(fig.axes[0].lines[-1].get_xdata())
        assert fig.axes[1].lines[-1].get_xdata().tolist() == [7]
    finally:
        plt.close(fig)
