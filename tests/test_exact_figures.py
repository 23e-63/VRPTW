"""Check printed numbers and visual encodings without rerunning the benchmark."""

import pytest

from vrptw.analysis.exact_figures import SCALES, _ratios, _timing

NAMES = [f"example{i}" for i in range(1, 10)]
PREFIX = (11, 12, 13)


def test_mean_plot_and_median_ratios():
    plt = pytest.importorskip("matplotlib.pyplot")
    # A single slow observation changes the arithmetic mean, not the median.
    times = {
        (n, name, i): (1.0, 2.0 if i < 4 else 42.0)
        for n in (*SCALES, *PREFIX)
        for name in NAMES
        for i in range(5)
    }
    timing = _timing(plt, times)
    heatmap = _ratios(plt, times)
    try:
        line = timing.axes[0].lines[1]
        assert list(line.get_xdata()) == list(SCALES)
        assert list(line.get_ydata()) == [10.0] * 4
        observed = [
            float(y) for series in timing.axes[1].collections for _, y in series.get_offsets()
        ]
        assert sorted(observed) == sorted(
            t for k, pair in times.items() if k[0] in SCALES for t in pair
        )
        assert heatmap.axes[-1].get_xscale() == "log"
        for ax, ns in zip(heatmap.axes[:2], (SCALES, PREFIX), strict=True):
            assert [label.get_text() for label in ax.texts] == ["2.00"] * (len(ns) * len(NAMES))
    finally:
        plt.close(timing)
        plt.close(heatmap)


def test_route_legend_totals():
    from vrptw.analysis.exact_routes import _vehicles
    from vrptw.core.schema import Customer, Instance, QuantizationSpec

    nodes = tuple(Customer(i, i, i, 0, i, 0, 50, 0) for i in range(4))
    d = tuple(tuple(abs(i - j) for i in range(4)) for j in range(4))
    inst = Instance("test", 3, 2, 4, QuantizationSpec(), nodes, d)
    row = dict(routes=[[3], [1, 2]], num_vehicles=2, objective_int=10)
    assert _vehicles(inst, row) == [(1, [0, 3, 0], 3, 6), (2, [0, 1, 2, 0], 3, 4)]
    with pytest.raises(ValueError):
        _vehicles(inst, dict(row, objective_int=9))
