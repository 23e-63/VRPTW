"""Rebuild the R1G3 report from reviewed pairs with no timed optimization."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import warnings
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from statistics import fmean, median, stdev

from vrptw.core.data_loader import load_processed_instance
from vrptw.experiment.study_plan import PROTOCOL, SCHEDULE, csv_bytes
from vrptw.experiment.study_review import CHECK, MAIN, require

from .exact_routes import _labels, _vehicles
from .study_summary import SCALES, read_cases, tables

INK = "#000000"
GRID = "#D9D9D9"
SHARED = "#666666"
WIDTH_MM = 160
EXAMPLE = "R1G3TUNE025020A01"
QUALITY = Path("data/quality.csv")


def figure_fonts():
    """Keep Latin text and numbers in DejaVu Sans, with a CJK family for Chinese."""
    from matplotlib import font_manager

    fonts = ["DejaVu Sans"]
    available = {entry.name for entry in font_manager.fontManager.ttflist}
    for family in (
        "Heiti SC",
        "Noto Sans SC",
        "WenQuanYi Zen Hei",
        "Microsoft YaHei",
        "SimHei",
        "Noto Sans CJK SC",
        "Arial Unicode MS",
    ):
        if family in available:
            fonts.append(family)
            break
    return fonts


def render(fig, name, dest, description):
    from matplotlib import pyplot as plt

    dest.mkdir(parents=True, exist_ok=True)
    path = dest / f"{name}.pdf"
    try:
        fig.savefig(
            path,
            bbox_inches=None,
            facecolor="white",
            transparent=False,
            metadata={
                "CreationDate": None,
                "ModDate": None,
                "Title": name,
                "Subject": description,
            },
        )
        return {
            "file": path.name,
            "width_mm": round(fig.get_figwidth() * 25.4, 2),
            "height_mm": round(fig.get_figheight() * 25.4, 2),
            "description": description,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    finally:
        plt.close(fig)


def solved_by_time(plt, rows):
    """Steps over all cases, including censored cases in the denominator."""
    from matplotlib.lines import Line2D

    raw_times = [r[k + "_solve_time_sec"] for r in rows for k in ("routes", "cp")]
    require(len(raw_times) == 160, "Must include all 80 pairs")
    require(all(t > 0 and math.isfinite(t) for t in raw_times), "Nonpositive or missing time")
    start = min(1e-4, 10 ** math.floor(math.log10(min(raw_times))))
    fig, axes = plt.subplots(1, 4, figsize=(WIDTH_MM / 25.4, 60 / 25.4), sharey=True)
    fig.subplots_adjust(left=0.055, right=0.99, bottom=0.245, top=0.748, wspace=0.14)
    axes[0].set_ylabel(
        "累计证优数（共 20 例）", rotation=0, ha="left", va="center", fontsize=8, color=INK
    )
    axes[0].yaxis.set_label_coords(0.02, 0.942, transform=fig.transFigure)
    for n, ax in zip(SCALES, axes, strict=True):
        part = [r for r in rows if r["scale"] == n]
        require(len(part) == 20, "Wrong number of maps")
        budget = part[0]["budget_sec"]
        ax.set_xscale("log", base=10)
        ax.set(xlim=(start, 600), ylim=(-1, 21))
        ax.set_xticks([0.001, 1, 100], [r"$10^{-3}$", "1", "100"])
        ax.minorticks_off()
        ax.set_yticks([0, 5, 10, 15, 20])
        ax.spines[["top", "right", "left", "bottom"]].set_visible(False)
        ax.tick_params(length=0, pad=3.5)
        ax.set_axisbelow(True)
        ax.grid(axis="y", color=GRID, lw=0.65)
        ax.axvline(budget, color=SHARED, lw=0.95, ls=(0, (1.2, 1.6)))
        panel = "abcd"[SCALES.index(n)]
        ax.set_title(f"({panel}) {n} 位客户 · {budget} 秒", fontsize=8.5, pad=5)
        for label, title, ls in (
            ("routes", "IR", "-"),
            ("cp", "独立端", (0, (3, 1.3))),
        ):
            times = sorted(
                r[label + "_solve_time_sec"] for r in part if r[label + "_status"] == "OPTIMAL"
            )
            require(all(t <= budget for t in times), "Late proof")
            ax.step(
                [start, *times, budget],
                [*range(len(times) + 1), len(times)],
                where="post",
                lw=1.45,
                ls=ls,
                label=title,
                color=INK,
            )
            ax.plot(
                budget,
                len(times),
                marker="o" if label == "routes" else "s",
                ms=3.1 if label == "routes" else 5.4,
                mec=INK,
                mfc=INK if label == "routes" else "none",
                mew=0.85,
                color=INK,
            )
    fig.legend(
        handles=[
            Line2D([], [], color=INK, lw=1.45, marker="o", ms=3.1, label="IR"),
            Line2D(
                [],
                [],
                color=INK,
                lw=1.45,
                ls=(0, (3, 1.3)),
                marker="s",
                mfc="white",
                ms=4.5,
                label="独立端",
            ),
            Line2D([], [], color=SHARED, lw=0.95, ls=(0, (1.2, 1.6)), label="求解时限"),
        ],
        loc="upper center",
        frameon=False,
        ncol=3,
        handlelength=2.5,
        fontsize=8.5,
        bbox_to_anchor=(0.61, 1.02),
    )
    fig.text(
        0.53, 0.035, "求解时间（秒，以 10 为底的对数刻度）", ha="center", fontsize=8, color=INK
    )
    return fig


def gap_comparison(plt, rows):
    """Same denominator for the incumbent excess and its independent bound."""
    from matplotlib.lines import Line2D

    fig, axes = plt.subplots(1, 2, figsize=(WIDTH_MM / 25.4, 71 / 25.4), sharey=True)
    fig.subplots_adjust(left=0.055, right=0.986, bottom=0.21, top=0.775, wspace=0.075)
    for ax, n in zip(axes, (50, 100), strict=True):
        group = sorted((r for r in rows if r["scale"] == n), key=lambda r: r["instance_id"])
        require(len(group) == 20, "Incomplete group")
        x = list(range(1, 21))
        attainable, limit, marked = [], [], []
        for i, r in zip(x, group, strict=True):
            require(r["instance_id"].startswith(f"R1G3TEST{n:03d}{i:03d}A"), "Wrong map ID")
            o, z, low = r["optimum"], r["cp_objective_int"], r["cp_best_bound_int"]
            require(
                None not in (o, z, low) and z > 0 and 0 <= low <= o <= z,
                "Need a proved optimum and consistent CP bounds",
            )
            attainable.append(100 * (z - o) / z)
            limit.append(100 * (z - low) / z)
            if r["cp_clock_alert"]:
                marked.append(i)
        top = max(30, 5 * math.ceil(max(limit) / 5))
        panel = "a" if n == 50 else "b"
        ax.set_title(f"({panel})  {n} 位客户  ·  {len(group)} 个算例", fontsize=9, pad=6)
        ax.set(xlim=(0.3, 20.7))
        ax.set_xticks([1, 5, 10, 15, 20])
        ax.set_ylim(-1.1, max(top + 1.1, ax.get_ylim()[1]))
        ax.set_yticks(range(0, int(ax.get_ylim()[1]), 5))
        ax.set_axisbelow(True)
        ax.grid(axis="y", color=GRID, lw=0.62)
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, pad=4)
        ax.vlines(x, attainable, limit, lw=1.05, color=SHARED)
        ax.plot(x, limit, ls="none", marker="s", ms=4.5, color=INK, mfc="white", mew=1.1)
        ax.plot(x, attainable, ls="none", marker="o", ms=3.3, color=INK)
        ax.plot(
            marked,
            [limit[i - 1] for i in marked],
            ls="none",
            marker="o",
            ms=8.5,
            mew=0.9,
            color=INK,
            mfc="none",
        )
    axes[0].set_ylabel(
        "占独立端可行距离的比例（%）", rotation=0, ha="left", va="center", fontsize=8, color=INK
    )
    axes[0].yaxis.set_label_coords(0.02, 0.942, transform=fig.transFigure)
    fig.legend(
        handles=[
            Line2D(
                [],
                [],
                ls="none",
                marker="s",
                mfc="white",
                color=INK,
                ms=4.5,
                label="独立端求解间隙",
            ),
            Line2D([], [], ls="none", marker="o", color=INK, ms=3.3, label="路线可缩短比例"),
            Line2D([], [], ls="none", marker="o", color=INK, mfc="none", ms=7, label="计时异常"),
        ],
        frameon=False,
        ncol=3,
        loc="upper center",
        bbox_to_anchor=(0.63, 1.005),
        fontsize=8,
        handlelength=1.0,
    )
    fig.text(0.54, 0.035, "组内算例编号", ha="center", fontsize=8, color=INK)
    return fig


def _route_directions(ax, coords, vehicles, common):
    """Place arrowheads on the actual directed arcs, clear of nodes and junctions."""
    from matplotlib.markers import MarkerStyle
    from matplotlib.path import Path as MarkerPath
    from matplotlib.transforms import Affine2D

    # A common physical unit lets us check the endpoint clearance at final print size.
    ax.apply_aspect()
    transform = ax.transData
    unit = 72 / ax.figure.dpi
    points = [(float(x) * unit, float(y) * unit) for x, y in transform.transform(coords)]
    origin, east, north = transform.transform([(0, 0), (1, 0), (0, 1)])
    require(
        math.isclose(math.dist(origin, east), math.dist(origin, north), rel_tol=1e-10),
        "Anisotropic route map",
    )
    edges = [(i, j) for _, r, _, _ in vehicles for i, j in zip(r[:-1], r[1:], strict=True)]
    head = MarkerPath([(0.55, 0), (-0.48, 0.43), (-0.29, 0), (-0.48, -0.43), (0.55, 0)])
    placed = []

    def clearance(x, y, start, end):
        space = min(
            math.hypot(x - px, y - py) - (5.8 if i == 0 else 3.3)
            for i, (px, py) in enumerate(points)
        )
        for a, b in edges:
            if (a, b) == (start, end):
                continue
            ax0, ay0 = points[a]
            dx, dy = points[b][0] - ax0, points[b][1] - ay0
            t = ((x - ax0) * dx + (y - ay0) * dy) / max(dx * dx + dy * dy, 1e-9)
            t = max(0.0, min(t, 1.0))
            space = min(space, math.hypot(x - ax0 - t * dx, y - ay0 - t * dy))
        for px, py in placed:
            space = min(space, math.hypot(x - px, y - py) - 3.5)
        return space

    for _, route, _, _ in vehicles:
        shared = tuple(route[1:-1]) in common
        arcs = list(zip(route[:-1], route[1:], strict=True))
        # One long interior arc is enough to orient each unchanged background route.
        if shared:
            arcs = [max(arcs[1:-1] or arcs, key=lambda e: math.dist(points[e[0]], points[e[1]]))]
        for i, j in arcs:
            x, y = points[i]
            dx, dy = points[j][0] - x, points[j][1] - y
            t = max(
                (k / 100 for k in range(24, 79, 2)),
                key=lambda f: min(clearance(x + f * dx, y + f * dy, i, j), 7) - abs(f - 0.54),
            )
            placed.append((x + t * dx, y + t * dy))
            rotation = Affine2D().rotate(math.atan2(dy, dx))
            ax.plot(
                (1 - t) * coords[i][0] + t * coords[j][0],
                (1 - t) * coords[i][1] + t * coords[j][1],
                marker=MarkerStyle(head, transform=rotation),
                ms=5.9 if shared else 7.15,
                color=SHARED if shared else INK,
                ls="none",
                mec="white",
                mew=0.42,
                zorder=2.5,
                gid=f"direction-{i}-{j}",
            )


def equal_cost(plt, root):
    """Identify the unique distance tie with distinct fleets in the development split."""
    from matplotlib.lines import Line2D

    path = root / "tune"
    meta = json.loads((path / "run_meta.json").read_text())
    selected = next(item["path"] for item in meta["inputs"] if item["instance_id"] == EXAMPLE)
    x = load_processed_instance(Path(selected))
    coords = [(p.x, p.y) for p in x.nodes]
    rows = [
        r
        for r in map(json.loads, (path / "runs.jsonl").read_text().splitlines())
        if r["instance_id"] == EXAMPLE
    ]
    rows.sort(key=lambda row: row["algorithm"] != MAIN)
    require(
        len(rows) == 2
        and all(r["optimal"] and r["objective_int"] == 584 for r in rows)
        and [r["num_vehicles"] for r in rows] == [6, 5],
        "Tie example changed",
    )
    common = set(map(tuple, rows[0]["routes"])) & set(map(tuple, rows[1]["routes"]))
    require(len(common) == 3, "Shared route count changed")
    fig, axes = plt.subplots(1, 2, figsize=(WIDTH_MM / 25.4, 94 / 25.4))
    fig.subplots_adjust(left=0.012, right=0.988, bottom=0.102, top=0.898, wspace=0.036)
    for ax, row, title in zip(axes, rows, ("(a)  IR", "(b)  独立端"), strict=True):
        vehicles = _vehicles(x, row)
        marker, area = ("o", 30) if row["algorithm"] == MAIN else ("D", 24)
        ax.set_aspect("equal", adjustable="box")
        ax.set(xlim=(-3, 73), ylim=(-1, 83))
        ax.set_autoscale_on(False)
        ax.set_axis_off()
        ax.set_title(
            f"{title}   ·   {len(vehicles)} 辆车   ·   总距离 {row['objective_int']} u",
            pad=14.5,
            fontsize=9.5,
            color=INK,
        )
        ax.text(
            0.5,
            1,
            f"{len(common)} 条共同路线 + {len(vehicles) - len(common)} 条独有路线",
            transform=ax.transAxes,
            ha="center",
            va="bottom",
            fontsize=8,
            color=INK,
        )
        # Physical scale in coordinate units. The cost itself is rounded per arc.
        ax.plot([62, 72], [2, 2], ls="-", color=INK, marker="|", ms=4, lw=1, gid="scale-bar")
        ax.text(67, 4.2, "10 u", fontsize=8, color=INK, ha="center", va="bottom")
        for _, route, _, _ in vehicles:
            shared = tuple(route[1:-1]) in common
            color = SHARED if shared else INK
            xs, ys = zip(*(coords[j] for j in route), strict=True)
            ax.plot(
                xs,
                ys,
                lw=1.15 if shared else 1.65,
                ls=(0, (4.5, 1.3)) if shared else "-",
                color=color,
                zorder=1 if shared else 2,
                solid_joinstyle="round",
                gid="shared" if shared else "changed",
            )
            if shared:
                # Back the hollow circle with an opaque white halo on both sides.
                ax.scatter(xs[1:-1], ys[1:-1], s=44, color="white", lw=0, zorder=3)
            ax.scatter(
                xs[1:-1],
                ys[1:-1],
                marker="o" if shared else marker,
                s=17 if shared else area,
                color="white" if shared else color,
                ec=color if shared else "white",
                lw=1.0,
                zorder=4,
                gid="shared-customers" if shared else "changed-customers",
            )
        _route_directions(ax, coords, vehicles, common)
        ax.scatter(
            *coords[0], s=62, marker="s", color=INK, ec="white", lw=1.2, zorder=5, gid="depot"
        )
        # Apply final print offsets (pt) after layout to keep unrelated labels fixed.
        labels = _labels(ax, coords, vehicles, 8)
        if row["algorithm"] == MAIN:
            dx, dy = labels[8].get_position()
            labels[8].set_position((dx, dy + 1.6))
        else:
            labels[10].set_position((9.5, -8.3))
            dx, dy = labels[25].get_position()
            labels[25].set_position((dx - 1.5, dy))
    fig.legend(
        handles=[
            Line2D(
                [],
                [],
                color=SHARED,
                ls=(0, (4.5, 1.3)),
                lw=1.15,
                marker="o",
                mfc="white",
                ms=4,
            ),
            Line2D([], [], color=INK, lw=1.65, marker="o", ms=5, mec="white", mew=0.8),
            Line2D([], [], color=INK, lw=1.65, marker="D", ms=4.5, mec="white", mew=0.8),
            Line2D([], [], color=INK, lw=1.5, marker=">", ms=5),
            Line2D([], [], color=INK, ls="none", marker="s", ms=5),
        ],
        labels=["共同路线", "IR 独有路线", "独立端独有路线", "行驶方向", "仓库 (35, 35)"],
        handlelength=2.35,
        handletextpad=0.55,
        columnspacing=1.7,
        loc="lower center",
        bbox_to_anchor=(0.5, -0.003),
        frameon=False,
        ncol=5,
        fontsize=8.5,
    )
    return fig


def cell(value, fmt="d", mult=1):
    if value is None:
        return "--"
    return format(mult * value, "," + fmt).replace(",", r"\,")


def block(rows, *, before=None):
    # Let the calling tabular end the last row immediately before \bottomrule.
    lines = []
    for i, row in enumerate(rows):
        if before and i in before:
            lines.append(before[i])
        lines.append(" & ".join(row) + (r" \\" if i < len(rows) - 1 else "%"))
    return "\n".join(lines) + "\n"


def input_table(path=QUALITY):
    """Read means from the frozen quality report, not from hand-copied percentages."""
    with path.open(encoding="utf-8", newline="") as source:
        records = list(csv.DictReader(source))
    rows = []
    for split, n in [("tune", 25), *(("test", n) for n in SCALES)]:
        group = [r for r in records if r["split"] == split and int(r["n"]) == n]
        metrics = {r["metric"]: Decimal(r["mean"]) for r in group}
        count = 50 if split == "tune" else 20
        require(
            len(metrics) == len(group) and {int(r["maps"]) for r in group} == {count},
            f"Missing or inconsistent quality rows for {split}/{n}",
        )
        values = [metrics[m] for m in ("demand", "radius", "nearest", "load")]
        values.append(100 * metrics["pair_rate"])
        formatted = [str(v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) for v in values]
        formatted[-1] += r"\%"
        rows.append(["调参" if split == "tune" else "测试", str(n), str(count), *formatted])
    return block(rows, before={1: r"\midrule"})


def route_table(root):
    """Include all depot legs and preserve the run's vehicle indices on both sides."""
    reviews = (root / "tune/reviews.jsonl").read_text().splitlines()
    review = next(r for r in map(json.loads, reviews) if r["instance_id"] == EXAMPLE)
    groups = []
    for key in ("left", "right"):
        vehicles = review[key]["routes"]
        require(sum(v["distance"] for v in vehicles) == 584, "Unexpected reviewed distance")
        groups.append({tuple(v["customers"]): (i, v) for i, v in enumerate(vehicles, 1)})
    left, right = groups
    shared = [r for r in left if r in right]
    require((len(left), len(right), len(shared)) == (6, 5, 3), "Unexpected route grouping")
    rows = []
    for r in [*shared, *(r for r in left if r not in right), *(r for r in right if r not in left)]:
        if r in shared:
            require(left[r][1] == right[r][1], "Shared routes differ in the replay")
        vehicle = (left if r in left else right)[r][1]
        rows.append(
            [
                str(left[r][0]) if r in left else "--",
                str(right[r][0]) if r in right else "--",
                "$" + r"\to ".join(map(str, (0, *r, 0))) + "$",
                *[str(vehicle[key]) for key in ("load", "return_time", "distance")],
            ]
        )
    return block(rows, before={len(shared): r"\midrule", len(left): r"\midrule"})


def clock_table(pairs):
    """Distinguish the experimental block from the map's ID within its size group."""
    with SCHEDULE.open(encoding="utf-8", newline="") as source:
        order = {
            r["instance_id"]: int(r["block"])
            for r in csv.DictReader(source)
            if r["split"] == "test" and r["algorithm"] == MAIN
        }
    flagged = [r for r in pairs if r["split"] == "test" and r["cp_clock_alert"]]
    require(len(flagged) == 3, "Unexpected clock alert count")
    rows = []
    for r in sorted(flagged, key=lambda item: order[item["instance_id"]]):
        name = r["instance_id"]
        suffix = name.removeprefix(f"R1G3TEST{r['scale']:03d}")
        require(suffix.endswith("A01") and len(suffix) == 6, "Unrecognised test map")
        rows.append(
            [
                str(order[name]),
                f"{r['scale']} / {int(suffix[:3]):02d}",
                str(r["budget_sec"]),
                cell(r["cp_solve_time_sec"], ".2f"),
                cell(r["cp_utc_sec"], ".2f"),
                cell(r["cp_best_bound_int"]),
                cell(r["cp_objective_int"]),
                cell(r["optimum"]),
            ]
        )
    return block(rows)


def observed_solutions(root):
    """Join first feasible trace points to the timed runs, with strict improvement semantics."""
    path = root / "test"
    first = {}
    for point in map(json.loads, (path / "traces.jsonl").read_text().splitlines()):
        if point["event"] == "first_feasible":
            key = point["run_id"]
            require(key not in first, "Duplicate first solution")
            first[key] = point
    results = {}
    for run in map(json.loads, (path / "runs.jsonl").read_text().splitlines()):
        key = run["instance_id"], run["algorithm"]
        require(run["run_id"] in first, "Missing first solution")
        point = first.pop(run["run_id"])
        require(key not in results, "Duplicate test run")
        require(point["elapsed_sec"] == run["first_feasible_sec"], "Wrong first solution")
        meta = run["metadata"]
        if run["algorithm"] == CHECK:
            require(meta["first_source"] == "routing", "Unexpected source for first solution")
            require(
                meta["best_source"] in {"routing", "cp_sat_callback", "cp_sat_response"}
                and point["objective_int"] >= meta["hint_distance"] >= run["objective_int"]
                and (meta["best_source"] == "routing")
                == (meta["hint_distance"] == run["objective_int"]),
                "Inconsistent two-stage solution history",
            )
        results[key] = point["objective_int"], meta.get("best_source")
    require(len(results) == 160 and not first, "Incomplete test runs")
    return results


def detail_table(groups):
    """Pair the two larger strata by display number only. The maps are unrelated."""
    lines = []
    for i, pair in enumerate(zip(groups[50], groups[100], strict=True), 1):
        line = [f"{i:02d}"]
        for n, r in zip((50, 100), pair, strict=True):
            require(r["instance_id"] == f"R1G3TEST{n:03d}{i:03d}A01", "Unexpected map")
            low, optimum, cost = r["cp_best_bound_int"], r["optimum"], r["cp_objective_int"]
            require(
                r["cp_status"] == "FEASIBLE"
                and r["cp_stop_reason"] == "TIME_LIMIT"
                and low <= optimum <= cost,
                "Check independent bounds and termination",
            )
            line.extend([cell(low), cell(cost), cell(optimum), cell(r["cp_solve_time_sec"], ".2f")])
        lines.append(line)
    return block(lines, before={i: r"\addlinespace[3pt]" for i in (5, 10, 15)})


def fragments(data, root):
    observations = observed_solutions(root)
    groups = {
        n: sorted(
            (r for r in data["paired"] if r["split"] == "test" and r["scale"] == n),
            key=lambda r: r["instance_id"],
        )
        for n in SCALES
    }
    overview, test, split, decomposition = [], [], [], []
    for n, rows in groups.items():
        p = next(r for r in data["proofs"] if r["group"] == f"test_{n}")
        require(
            len(rows) == p["joint_feasible"] == p["dual"] + p["routes_only"] == 20
            and len({r["budget_sec"] for r in rows}) == 1,
            "The report needs 20 paired maps per scale with IR proofs",
        )
        gap = fmean(r["cp_gap"] for r in rows)
        reduction = fmean(
            (r["cp_objective_int"] - r["optimum"]) / r["cp_objective_int"] for r in rows
        )
        require(math.isclose(reduction, -p["mean_relative_delta"]), "Inconsistent denominators")
        # Average the fractions for individual instances, never ratios of group means.
        residual = fmean(
            (r["optimum"] - r["cp_best_bound_int"]) / r["cp_objective_int"] for r in rows
        )
        excess = fmean((r["cp_objective_int"] - r["optimum"]) / r["optimum"] for r in rows)
        require(math.isclose(gap, reduction + residual), "Inconsistent CP gap decomposition")
        decomposition.append(
            [str(n)] + [cell(x, ".2f", 100) for x in (gap, reduction, residual, excess)]
        )
        overview.append(
            [
                str(n),
                cell(rows[0]["budget_sec"]),
                cell(p["dual"] + p["routes_only"]),
                cell(p["dual"] + p["cp_only"]),
                cell(p["ties"]),
                cell(gap, ".2f", 100),
                cell(reduction, ".2f", 100),
            ]
        )
        for alg, label in ((MAIN, "IR"), (CHECK, "独立端")):
            stats = next(
                r for r in data["solvers"] if r["group"] == f"test_{n}" and r["algorithm"] == alg
            )
            first_error = median(
                (observations[r["instance_id"], alg][0] - r["optimum"]) / r["optimum"] for r in rows
            )
            test.append(
                [
                    str(n),
                    label,
                    cell(stats["median_first_sec"], ".2f", 1000),
                    cell(first_error, ".2f", 100),
                    cell(stats["median_sec"], ".4f"),
                    cell(stats["mean_vehicles"], ".2f"),
                    cell(stats["optimal"]),
                    cell(stats["time_limit"]),
                ]
            )
        early = sum(observations[r["instance_id"], CHECK][1] == "routing" for r in rows)
        split.append(
            [
                str(n),
                str(early),
                str(len(rows) - early),
                cell(p["routes_wins"]),
                cell(p["ties"]),
                cell(p["mean_distance_delta"], ".2f"),
                cell(stdev(r["distance_delta"] for r in rows), ".2f"),
                cell(p["mean_relative_delta"], ".2f", 100),
            ]
        )
    standard = []
    counts = {"R1": [0, 0, 0], "R2": [0, 0, 0]}
    for r in data["paired"]:
        if r["split"] != "standard":
            continue
        label = {"left_optimal": "仅 IR", "right_optimal": "仅独立端", "dual_optimal": "双证"}.get(
            r["category"], "未证"
        )
        require((label == "未证") == (r["proof"] == "none"), "Unexpected proof category")
        if r["proof"] == "none":
            require(
                r["routes_limit_at"] == "route_buffer" and r["cp_stop_reason"] == "TIME_LIMIT",
                "Check unproved benchmark stops",
            )
        counts[r["instance_id"][:2]][("双证", "仅 IR", "未证").index(label)] += 1
        line = [r["instance_id"], cell(r["reference"])]
        for k in ("routes", "cp"):
            line.extend(
                [
                    cell(r[k + "_best_bound_int"]),
                    cell(r[k + "_objective_int"]),
                    cell(r[k + "_solve_time_sec"], ".2f"),
                ]
            )
        line.extend(
            [f"$[{cell(r['lower'])},{cell(r['upper'])}]$", cell(r["gap"], ".2f", 100), label]
        )
        standard.append(line)
    return {
        "decomposition": block(decomposition),
        "series": block([[key, *map(str, nums)] for key, nums in counts.items()]),
        "clock": clock_table(data["paired"]),
        "overview": block(overview),
        "test": block(test, before={i: r"\addlinespace[2pt]" for i in range(2, len(test), 2)}),
        "evidence": block(split),
        "details": detail_table(groups),
        "standard": block(standard, before={7: r"\midrule"}),
    }


def main():
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("results/published/exact"))
    parser.add_argument("--figures", type=Path, default=Path("report/figures/exact"))
    parser.add_argument("--tables", type=Path, default=Path("report/src/tables/exact"))
    args = parser.parse_args()
    fonts = figure_fonts()
    require(len(fonts) > 1, "请安装简体中文字体（例如 Noto Sans SC）后重新制图。")
    rows = read_cases(args.root)
    data = tables(rows, json.loads(PROTOCOL.read_text()))
    for table, content in data.items():
        require(csv_bytes(content) == (args.root / (table + ".csv")).read_bytes(), "Stale summary")
    quality_hash = hashlib.sha256(QUALITY.read_bytes()).hexdigest()
    require(
        f"{quality_hash}  {QUALITY.name}"
        in (QUALITY.parent / "SHA256SUMS").read_text().splitlines(),
        "Quality statistics differ from the data freeze",
    )
    args.tables.mkdir(parents=True, exist_ok=True)
    parts = dict(fragments(data, args.root), inputs=input_table(), routes=route_table(args.root))
    for name, fragment in parts.items():
        (args.tables / ("r1g3_" + name + ".tex")).write_text(fragment)
    style = {
        "font.family": fonts,
        "font.size": 8,
        "text.color": INK,
        "axes.titlecolor": INK,
        "xtick.color": INK,
        "ytick.color": INK,
        "pdf.fonttype": 42,
        "savefig.bbox": None,
        "savefig.transparent": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "path.simplify": False,
    }
    with warnings.catch_warnings(), plt.rc_context(style):
        warnings.filterwarnings("error", message=r"Glyph .* missing from font")
        test = [r for r in rows if r["split"] == "test"]
        outputs = [
            render(
                solved_by_time(plt, test),
                "r1g3_proofs",
                args.figures,
                "各规模随时间累计证优的算例数。横轴为以 10 为底的对数刻度。"
                "每组 20 例，未证优的算例保留在分母中。",
            ),
            render(
                gap_comparison(plt, test),
                "r1g3_gaps",
                args.figures,
                "求解间隙和路线可缩短比例均以独立端的可行距离为分母。"
                "50 和 100 位客户两组按算例编号排列，外圈标记计时异常的运行。",
            ),
            render(
                equal_cost(plt, args.root),
                "r1g3_equal_cost",
                args.figures,
                f"{EXAMPLE} 的两组最优路线总距离均为 584 u。灰色虚线表示 3 条共同路线。"
                "实线上的实心圆表示 IR 的 3 条独有路线，实心菱形表示独立端的 2 条独有路线。"
                "箭头指示行驶方向。横纵轴等比例，1 u 为一个坐标单位，标尺长 10 u。",
            ),
        ]
    record = {
        "study": "R1G3-exact-v1",
        "matplotlib": matplotlib.__version__,
        "backend": matplotlib.get_backend(),
        "font_families": fonts,
        "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "route_helpers_sha256": hashlib.sha256(
            Path(__file__).with_name("exact_routes.py").read_bytes()
        ).hexdigest(),
        "quality_sha256": quality_hash,
        "schedule_sha256": hashlib.sha256(SCHEDULE.read_bytes()).hexdigest(),
        "tables_sha256": {
            name: hashlib.sha256(part.encode()).hexdigest() for name, part in parts.items()
        },
        "inputs_sha256": {
            k: hashlib.sha256((args.root / k).read_bytes()).hexdigest()
            for k in (
                "paired.csv",
                "tune/checksums.json",
                "test/checksums.json",
                "standard/checksums.json",
            )
        },
        "palette": dict(ir=INK, cp=INK, shared=SHARED, ink=INK, text=INK, grid=GRID),
        "outputs": outputs,
    }
    (args.figures / "r1g3_manifest.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )


if __name__ == "__main__":
    main()
