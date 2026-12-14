"""Rebuild the R1G3 report from reviewed pairs with no timed optimization."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

from vrptw.core.data_loader import load_processed_instance
from vrptw.experiment.study_plan import PROTOCOL, csv_bytes
from vrptw.experiment.study_review import MAIN, require

from .exact_routes import _labels, _vehicles
from .study_summary import SCALES, read_cases, tables

INK = "#153047"
SHADOW = "#53697B"
GRID = "#D3DFE5"
ROUTE = "#004F49"
CP = "#B94C14"
SHARED = "#7F8A91"
WIDTH_MM = 160
EXAMPLE = "R1G3TUNE025020A01"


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
    fig.subplots_adjust(left=0.086, right=0.99, bottom=0.245, top=0.748, wspace=0.14)
    axes[0].set_ylabel("Optimal proofs (of 20)", fontsize=8, color=INK)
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
        ax.set_title(f"n = {n}  ·  {budget} s", fontsize=8.5, pad=5, fontweight="bold")
        for label, title, color, ls in (
            ("routes", "IR", ROUTE, "-"),
            ("cp", "CP-SAT", CP, (0, (3, 1.3))),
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
                color=color,
            )
            ax.plot(
                budget,
                len(times),
                marker="o" if label == "routes" else "s",
                ms=3.1 if label == "routes" else 5.4,
                mec=color,
                mfc=color if label == "routes" else "none",
                mew=0.85,
                color=color,
            )
    fig.legend(
        handles=[
            Line2D([], [], color=ROUTE, lw=1.45, marker="o", ms=3.1, label="IR"),
            Line2D(
                [],
                [],
                color=CP,
                lw=1.45,
                ls=(0, (3, 1.3)),
                marker="s",
                mfc="white",
                ms=4.5,
                label="CP-SAT",
            ),
            Line2D([], [], color=SHARED, lw=0.95, ls=(0, (1.2, 1.6)), label="Budget"),
        ],
        loc="upper center",
        frameon=False,
        ncol=3,
        handlelength=2.5,
        fontsize=8.5,
        bbox_to_anchor=(0.5, 1.02),
    )
    fig.text(0.53, 0.025, "Solve time (seconds, log₁₀ scale)", ha="center", fontsize=8, color=INK)
    return fig


def gap_comparison(plt, rows):
    """Same denominator for the incumbent excess and its CP-SAT upper limit."""
    from matplotlib.lines import Line2D

    fig, axes = plt.subplots(1, 2, figsize=(WIDTH_MM / 25.4, 71 / 25.4), sharey=True)
    fig.subplots_adjust(left=0.094, right=0.986, bottom=0.21, top=0.775, wspace=0.075)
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
        ax.set_title(f"n = {n}   ·   20 maps", fontsize=9, pad=6, fontweight="bold")
        ax.set(xlim=(0.3, 20.7))
        ax.set_xticks([1, 5, 10, 15, 20])
        ax.set_ylim(-1.1, max(top + 1.1, ax.get_ylim()[1]))
        ax.set_yticks(range(0, int(ax.get_ylim()[1]), 5))
        ax.set_axisbelow(True)
        ax.grid(axis="y", color=GRID, lw=0.62)
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, pad=4)
        ax.vlines(x, attainable, limit, lw=1.05, color=SHARED)
        ax.plot(x, limit, ls="none", marker="s", ms=4.5, color=CP, mfc="white", mew=1.1)
        ax.plot(x, attainable, ls="none", marker="o", ms=3.3, color=ROUTE)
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
    axes[0].set_ylabel("Share of CP-SAT distance (%)", color=INK, fontsize=8)
    fig.legend(
        handles=[
            Line2D(
                [], [], ls="none", marker="s", mfc="white", color=CP, ms=4.5, label="CP-SAT gap"
            ),
            Line2D([], [], ls="none", marker="o", color=ROUTE, ms=3.3, label="Reducible distance"),
            Line2D(
                [], [], ls="none", marker="o", color=INK, mfc="none", ms=7, label="Clock affected"
            ),
        ],
        frameon=False,
        ncol=3,
        loc="upper center",
        bbox_to_anchor=(0.5, 1.005),
        fontsize=8,
        handlelength=1.0,
    )
    fig.text(0.54, 0.028, "Map ID within scale", ha="center", fontsize=8, color=INK)
    return fig


def equal_cost(plt, root):
    """Identify the unique distance tie with distinct fleets in the development split."""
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
    fig, axes = plt.subplots(1, 2, figsize=(WIDTH_MM / 25.4, 83 / 25.4))
    fig.subplots_adjust(left=0.025, right=0.975, bottom=0.036, top=0.882, wspace=0.07)
    for ax, row, title, ink in zip(axes, rows, ("IR", "CP-SAT"), (ROUTE, CP), strict=True):
        vehicles = _vehicles(x, row)
        ax.set_aspect("equal", adjustable="box")
        ax.set(xlim=(-4, 76), ylim=(-3, 83))
        ax.set_axis_off()
        ax.set_title(
            f"{title}   ·   {len(vehicles)} vehicles   ·   {row['objective_int']} units",
            pad=7,
            fontsize=9,
            color=ink,
            fontweight="bold",
        )
        # Physical scale in coordinate units. The cost itself is rounded per arc.
        ax.plot([64, 74], [1, 1], ls="-", color=INK, marker="|", ms=4, lw=1)
        ax.text(69, 3.6, "10 u", fontsize=7.5, color=INK, ha="center", va="bottom")
        for _, route, _, _ in vehicles:
            shared = tuple(route[1:-1]) in common
            color = SHARED if shared else ink
            xs, ys = zip(*(coords[j] for j in route), strict=True)
            ax.plot(
                xs,
                ys,
                lw=1.0 if shared else 1.6,
                ls=(0, (3, 1.5)) if shared else "-",
                color=color,
                zorder=1 if shared else 2,
                solid_joinstyle="round",
            )
            ax.scatter(
                xs[1:-1],
                ys[1:-1],
                s=15,
                color="white" if shared else color,
                ec=color if shared else "white",
                lw=0.9 if shared else 0.48,
                zorder=3,
            )
            if not shared:
                dx, dy = xs[1] - xs[0], ys[1] - ys[0]
                ax.plot(
                    xs[0] + 0.62 * dx,
                    ys[0] + 0.62 * dy,
                    marker=(3, 0, math.degrees(math.atan2(dy, dx)) - 90),
                    ms=5.6,
                    ls="none",
                    color=color,
                    mec="white",
                    mew=0.36,
                    zorder=4,
                )
        ax.scatter(*coords[0], s=43, marker="s", color=INK, ec="white", lw=0.58, zorder=5)
        _labels(ax, coords, vehicles, 7.8)
    return fig


def cell(value, fmt="d", mult=1):
    return "--" if value is None else format(mult * value, fmt)


def block(rows):
    # Let the calling tabular end the last row immediately before \bottomrule.
    return (r" \\" + "\n").join(" & ".join(row) for row in rows) + "%\n"


def fragments(data):
    test = []
    split = []
    for record in data["solvers"]:
        if not record["group"].startswith("test_"):
            continue
        n = record["group"].split("_")[1]
        test.append(
            [
                n,
                "IR" if record["algorithm"] == MAIN else "CP-SAT",
                *[cell(record[k]) for k in ("feasible", "optimal", "time_limit", "resource_limit")],
                cell(record["median_first_sec"], ".2f", 1000),
                cell(record["median_sec"], ".4f" if record["median_sec"] < 0.1 else ".2f"),
                cell(record["mean_gap"], ".2f", 100),
            ]
        )
    for record in data["proofs"]:
        if record["group"] == "tune_25":
            continue
        group = record["group"]
        split.append(
            [
                group.split("_")[1] if "_" in group else "合计",
                *[
                    cell(record[k])
                    for k in (
                        "dual",
                        "routes_only",
                        "cp_only",
                        "unproved",
                        "routes_wins",
                        "ties",
                        "cp_wins",
                    )
                ],
                cell(record["mean_relative_delta"], ".2f", 100),
            ]
        )
    standard = []
    for r in data["paired"]:
        if r["split"] != "standard":
            continue
        label = {"single": "单证", "dual": "双证", "none": "未证"}[r["proof"]]
        standard.append(
            [
                r["instance_id"],
                cell(r["reference"]),
                *[
                    cell(r[k])
                    for k in ("routes_objective_int", "cp_objective_int", "lower", "upper")
                ],
                cell(r["gap"], ".2f", 100),
                label,
            ]
        )
    return {"test": block(test), "evidence": block(split), "standard": block(standard)}


def main():
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("results/published/exact"))
    parser.add_argument("--figures", type=Path, default=Path("report/figures/exact"))
    parser.add_argument("--tables", type=Path, default=Path("report/src/tables/exact"))
    args = parser.parse_args()
    rows = read_cases(args.root)
    data = tables(rows, json.loads(PROTOCOL.read_text()))
    for table, content in data.items():
        require(csv_bytes(content) == (args.root / (table + ".csv")).read_bytes(), "Stale summary")
    args.tables.mkdir(parents=True, exist_ok=True)
    for name, fragment in fragments(data).items():
        (args.tables / ("r1g3_" + name + ".tex")).write_text(fragment)
    with plt.rc_context(
        {
            "font.family": "DejaVu Sans",
            "font.size": 8,
            "text.color": INK,
            "axes.titlecolor": INK,
            "xtick.color": SHADOW,
            "ytick.color": SHADOW,
            "pdf.fonttype": 42,
            "savefig.bbox": None,
            "savefig.transparent": False,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "path.simplify": False,
        }
    ):
        test = [r for r in rows if r["split"] == "test"]
        outputs = [
            render(
                solved_by_time(plt, test),
                "r1g3_proofs",
                args.figures,
                "Number proved optimal by time on a common base-10 scale. "
                "All 20 maps per scale remain in the denominator, including censored runs.",
            ),
            render(
                gap_comparison(plt, test),
                "r1g3_gaps",
                args.figures,
                "CP-SAT gap and reducible distance, both divided by the CP-SAT incumbent. "
                "All 50- and 100-customer tests in ID order. Rings mark UTC clock differences.",
            ),
            render(
                equal_cost(plt, args.root),
                "r1g3_equal_cost",
                args.figures,
                f"{EXAMPLE}. Equal integer distance, different fleets. "
                "Dashed routes are shared. Bars denote 10 coordinate units.",
            ),
        ]
    record = {
        "study": "R1G3-exact-v1",
        "matplotlib": matplotlib.__version__,
        "backend": matplotlib.get_backend(),
        "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "inputs_sha256": {
            k: hashlib.sha256((args.root / k).read_bytes()).hexdigest()
            for k in ("paired.csv", "tune/checksums.json", "test/checksums.json")
        },
        "palette": dict(ir=ROUTE, cp=CP, shared=SHARED, ink=INK, text=SHADOW),
        "outputs": outputs,
    }
    (args.figures / "r1g3_manifest.json").write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n"
    )


if __name__ == "__main__":
    main()
