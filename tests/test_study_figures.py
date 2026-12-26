"""Test the plotted evidence, including censoring, without reproducing timed runs."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from vrptw.analysis.study_figures import (
    EXAMPLE,
    SCALES,
    WIDTH_MM,
    equal_cost,
    figure_fonts,
    fragments,
    gap_comparison,
    input_table,
    observed_solutions,
    route_table,
    solved_by_time,
)
from vrptw.analysis.study_summary import case, describe, solver_stats
from vrptw.experiment.study_review import CHECK, MAIN

PUBLISHED = Path("results/published/exact")
TABLES = Path("report/src/tables/exact")


def assert_print_colors(fig):
    from matplotlib.colors import to_rgb
    from matplotlib.lines import Line2D
    from matplotlib.text import Text

    for label in fig.findobj(Text):
        if label.get_text():
            assert to_rgb(label.get_color()) == (0, 0, 0)
    for line in fig.findobj(Line2D):
        assert len(set(to_rgb(line.get_color()))) == 1
    for ax in fig.axes:
        for group in ax.collections:
            for color in [*group.get_facecolors(), *group.get_edgecolors()]:
                assert color[0] == color[1] == color[2]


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
        assert_print_colors(fig)
        assert fig.get_figwidth() * 25.4 == pytest.approx(WIDTH_MM)
        assert len({a.get_xlim() for a in fig.axes}) == 1
        assert "累计证优" in fig.axes[0].get_ylabel()
        assert fig.axes[0].yaxis.label.get_rotation() == 0
        assert "对数刻度" in fig.texts[0].get_text()
        assert [t.get_text() for t in fig.legends[0].texts] == ["IR", "独立端", "求解时限"]
        for n, ax in zip(SCALES, fig.axes, strict=True):
            assert f"{n} 位客户" in ax.get_title()
            assert ax.get_xscale() == "log"
            traces = {ln.get_label(): ln for ln in ax.lines if ln.get_label() in ("IR", "独立端")}
            for name in ("IR", "独立端"):
                ln = traces[name]
                assert ln.is_dashed() == (name == "独立端")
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
        assert_print_colors(fig)
        assert len({a.get_ylim() for a in fig.axes}) == 1
        assert "独立端可行距离" in fig.axes[0].get_ylabel()
        assert fig.axes[0].yaxis.label.get_rotation() == 0
        assert fig.texts[0].get_text() == "组内算例编号"
        assert [t.get_text() for t in fig.legends[0].texts] == [
            "独立端求解间隙",
            "路线可缩短比例",
            "计时异常",
        ]
        for ax in fig.axes:
            segments = ax.collections[0].get_segments()
            assert len(segments) == 20
            for index, pair in enumerate(segments, 1):
                assert pair.tolist() == [[index, 10.0], [index, 20.0]]
        assert not len(fig.axes[0].lines[-1].get_xdata())
        assert fig.axes[1].lines[-1].get_xdata().tolist() == [7]
    finally:
        plt.close(fig)


def test_input_table_uses_frozen_ordered_pair_rate():
    table = input_table()
    assert table == (TABLES / "r1g3_inputs.tex").read_text()
    row = next(line for line in table.splitlines() if line.startswith("测试 & 25 &"))
    expected = 7150 / (20 * 25 * 24)
    assert f"{expected:.2%}".replace("%", r"\%") in row


def test_route_table_preserves_shared_routes_and_depot_returns():
    table = route_table(PUBLISHED)
    assert table == (TABLES / "r1g3_routes.tex").read_text()
    groups = table.split(r"\midrule")
    assert [group.count("$0") for group in groups] == [3, 3, 2]
    assert table.count(r"\to 0$") == 8
    assert r"6 & -- & $0\to 15\to 2\to 0$" in groups[1]
    assert r"-- & 4 & $0\to 15\to 3\to 6\to 22\to 7\to 12\to 0$" in groups[2]


def drawn_arcs(ax, xy):
    from matplotlib.backend_bases import RendererBase

    # Capture the actual tip sent to the renderer, including the marker rotation.
    class MarkerRenderer(RendererBase):
        def draw_markers(self, gc, marker_path, marker_trans, *args, **kwargs):
            self.tip = marker_trans.transform(marker_path.vertices)[0]

    arcs = set()
    for line in ax.lines:
        if not (line.get_gid() or "").startswith("direction-"):
            continue
        _, u, v = line.get_gid().split("-")
        i, j = int(u), int(v)
        x, y = xy[i]
        dx, dy = xy[j][0] - x, xy[j][1] - y
        px, py = line.get_xydata()[0]
        assert (px - x) * dy == pytest.approx((py - y) * dx)
        assert 0 < (px - x) * dx + (py - y) * dy < dx**2 + dy**2
        renderer = MarkerRenderer()
        line.draw(renderer)
        tx, ty = renderer.tip
        assert tx * dy == pytest.approx(ty * dx, abs=1e-9)
        assert tx * dx + ty * dy > 0
        assert (i, j) not in arcs
        arcs.add((i, j))
    return arcs


def test_printed_route_directions_geometry_and_halos():
    plt = pytest.importorskip("matplotlib.pyplot")
    from matplotlib.colors import to_rgba

    nodes = json.loads(Path(f"data/processed/tune/n25/{EXAMPLE}.json").read_text())["nodes"]
    xy = [(p["x"], p["y"]) for p in nodes]
    runs = {
        r["algorithm"]: [tuple(path) for path in r["routes"]]
        for r in map(json.loads, (PUBLISHED / "tune/runs.jsonl").read_text().splitlines())
        if r["instance_id"] == EXAMPLE
    }
    common = set(runs["exact_dp"]) & set(runs["exact_cpsat"])
    with plt.rc_context({"font.family": figure_fonts()}):
        fig = equal_cost(plt, PUBLISHED)
    try:
        fig.canvas.draw()
        assert len(common) == 3
        scales = []
        for ax, name in zip(fig.axes, ("exact_dp", "exact_cpsat"), strict=True):
            origin, east, north = ax.transData.transform([(0, 0), (1, 0), (0, 1)])
            scales.extend([math.dist(origin, east), math.dist(origin, north)])
            heads = drawn_arcs(ax, xy)
            lines = [line for line in ax.lines if line.get_gid() in ("shared", "changed")]
            for line, seq in zip(lines, runs[name], strict=True):
                path = (0, *seq, 0)
                assert list(map(tuple, line.get_xydata())) == [xy[i] for i in path]
                arcs = set(zip(path[:-1], path[1:], strict=True))
                if seq in common:
                    assert len(arcs & heads) == 1
                    assert line.is_dashed() and line.get_linewidth() >= 1
                else:
                    assert arcs <= heads
                heads -= arcs
            assert not heads
            outlines = [a for a in ax.collections if a.get_gid() in ("depot", "changed-customers")]
            assert len(outlines) == len(lines) - len(common) + 1
            for dots in outlines:
                assert tuple(dots.get_edgecolors()[0]) == to_rgba("white")
                assert dots.get_linewidths()[0] >= 1
            halos = [a for a in ax.collections if a.get_zorder() == 3]
            assert len(halos) == len(common)
            assert all(tuple(a.get_facecolors()[0]) == to_rgba("white") for a in halos)
        assert max(scales) == pytest.approx(min(scales), rel=1e-10)
    finally:
        plt.close(fig)


def test_route_legend_counts_units_and_customer_labels():
    plt = pytest.importorskip("matplotlib.pyplot")
    from matplotlib.colors import to_rgb
    from matplotlib.markers import MarkerStyle
    from matplotlib.text import Annotation

    with plt.rc_context({"font.family": figure_fonts()}):
        fig = equal_cost(plt, PUBLISHED)
    try:
        fig.canvas.draw()
        assert_print_colors(fig)
        legend = fig.legends[0]
        keys = dict(zip((t.get_text() for t in legend.texts), legend.legend_handles, strict=True))
        assert list(keys) == [
            "共同路线",
            "IR 独有路线",
            "独立端独有路线",
            "行驶方向",
            "仓库 (35, 35)",
        ]
        assert keys["共同路线"].is_dashed()
        for ax, name, marker in zip(fig.axes, ("IR", "独立端"), ("o", "D"), strict=True):
            sample = keys["IR 独有路线" if name == "IR" else "独立端独有路线"]
            assert to_rgb(sample.get_color()) == (0, 0, 0) and sample.get_linestyle() == "-"
            assert sample.get_marker() == marker
            style = MarkerStyle(marker)
            shape = style.get_path().transformed(style.get_transform())
            for points in ax.collections:
                if points.get_gid() == "changed-customers":
                    assert points.get_paths()[0].vertices == pytest.approx(shape.vertices)
        bounds = legend.get_window_extent()
        assert 0 < bounds.x0 < bounds.x1 < fig.bbox.width
        assert 0 < bounds.y0 < bounds.y1 < min(ax.bbox.y0 for ax in fig.axes)
        for ax, fleet in zip(fig.axes, (6, 5), strict=True):
            assert f"{fleet} 辆车" in ax.get_title() and "584 u" in ax.get_title()
            text = {item.get_text() for item in ax.texts}
            assert "10 u" in text
            assert f"3 条共同路线 + {fleet - 3} 条独有路线" in text
            labels = {int(t.get_text()): t for t in ax.texts if isinstance(t, Annotation)}
            assert set(labels) == set(range(1, 26))
            if fleet == 6:
                assert labels[8].get_position()[1] > 9
            else:
                assert labels[25].get_position()[0] < -13
                ten = labels[10]
                x, y = ax.transData.transform(ten.xy)
                box = ten.get_window_extent()
                assert box.x0 > x and box.y1 < y
    finally:
        plt.close(fig)


def test_published_test_and_standard_tables_match_recorded_runs():
    """Rebuild the reporting tables without solving instances or calling the full audit."""
    pairs = []
    for split in ("test", "standard"):
        root = PUBLISHED / split
        runs = {
            (r["instance_id"], r["algorithm"]): r
            for r in map(json.loads, (root / "runs.jsonl").read_text().splitlines())
        }
        for review in map(json.loads, (root / "reviews.jsonl").read_text().splitlines()):
            pair = {alg: runs[review["instance_id"], alg] for alg in (MAIN, CHECK)}
            pairs.append(case(review, pair))
    pairs.sort(key=lambda r: r["instance_id"])
    proofs, solvers = [], []
    for n in SCALES:
        group = [r for r in pairs if r["split"] == "test" and r["scale"] == n]
        proofs.append(describe(f"test_{n}", group))
        for alg, prefix in ((MAIN, "routes"), (CHECK, "cp")):
            solvers.append(solver_stats(f"test_{n}", group, alg, prefix))
    parts = fragments(dict(paired=pairs, proofs=proofs, solvers=solvers), PUBLISHED)
    assert set(parts) == {
        "overview",
        "test",
        "evidence",
        "details",
        "standard",
        "clock",
        "decomposition",
        "series",
    }
    assert "50 & 9.72 & 2.04 & 7.68 & 2.10" in parts["decomposition"]
    assert "100 & 19.69 & 6.39 & 13.30 & 6.88" in parts["decomposition"]
    assert parts["decomposition"].count("& 0.00 & 0.00 & 0.00 & 0.00") == 2
    assert "R1 & 1 & 6 & 0" in parts["series"] and "R2 & 1 & 0 & 6" in parts["series"]
    for name, part in parts.items():
        assert part == (TABLES / f"r1g3_{name}.tex").read_text()
    assert "50 & 120 & 20 & 0 & 2 & 9.72 & 2.04" in parts["overview"]
    assert "100 & 300 & 20 & 0 & 0 & 19.69 & 6.39" in parts["overview"]
    assert "25 & IR & 0.13 & 170.89" in parts["test"]
    assert "03 & 682 & 754 & 754" in parts["details"]
    assert "08 & 783 & 824 & 824" in parts["details"]
    assert "34 & 50 / 12 & 120 & 93.94 & 109.60 & 769 & 871 & 840" in parts["clock"]
    assert parts["standard"].count("未证") == 6
    assert parts["standard"].count("仅 IR") == 6
    assert parts["standard"].count("双证") == 2


def test_first_attainment_differs_from_proof_and_first_feasible():
    observed = observed_solutions(PUBLISHED)
    late = [key for key, (_, stage) in observed.items() if key[1] == CHECK and stage != "routing"]
    assert len(observed) == 160 and len(late) == 25
    for number, optimum in [(3, 754), (8, 824)]:
        first, stage = observed[f"R1G3TEST050{number:03d}A01", CHECK]
        assert first > optimum and stage == "routing"
