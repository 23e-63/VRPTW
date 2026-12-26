"""Recreate the four-method route comparison from the repository root."""

import csv
import json
import sys
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt

from vrptw.analysis.study_figures import figure_fonts

name = "R1G3TEST010013A01"
base = Path("results/published")
inp = json.loads(Path("data/processed/test/n10", name + ".json").read_text())
nodes = inp["nodes"]
d = inp["distance_matrix_int"]
points = [(x["x"], x["y"]) for x in nodes]
with (base / "exact/test/runs.csv").open() as f:
    (ir,) = [
        r
        for r in csv.DictReader(f)
        if r["instance_id"] == name and r["variant"] == "integer_routes"
    ]
assert ir["optimal"] == "True" and ir["objective_int"] == ir["best_bound_int"] == "293"


def read(path, variant):
    with path.open() as f:
        rows = [json.loads(line) for line in f if name in line]
    return [r["routes"] for r in rows if r["instance_id"] == name and r["variant"] == variant]


(ls,) = read(base / "heuristic/r1g3_independent_test/runs.jsonl", "insertion_plus_ls")
lns = read(base / "lns/test-shared-init/runs.jsonl", "alternating")
mmas = read(next((base / "aco/batches").glob("*" + name + "/runs.jsonl")), "mmas")
opt = json.loads(ir["routes"])
assert mmas == [opt] * 3 and lns == [ls] * 3


def check(paths):
    assert sorted(i for p in paths for i in p) == list(range(1, 11))
    costs = []
    for p in paths:
        load = 0
        t = 0
        total = 0
        for u, v in zip([0] + p, p + [0], strict=True):
            stop = nodes[v]
            load += stop["demand"]
            total += d[u][v]
            t = max(t + d[u][v], stop["ready_time_int"])
            assert t <= stop["due_date_int"] and load <= 100
            t += stop["service_time_int"]
        costs.append(total)
    return costs


assert check(ls) == [131, 134, 124] and check(opt) == [88, 94, 111]
mpl.rcParams.update({"font.family": figure_fonts(), "font.size": 9.5, "axes.unicode_minus": False})
fig, axes = plt.subplots(1, 2, figsize=(7.1, 3.45))
fig.subplots_adjust(left=0.019, right=0.981, top=0.86, bottom=0.108, wspace=0.015)
for ax, routes, title in zip(
    axes,
    [ls, opt],
    ["（a）局部搜索与大邻域搜索", "（b）整数路线搜索与蚁群算法"],
    strict=True,
):
    ax.set_aspect("equal")
    ax.set_xlim(-2, 74)
    ax.set_ylim(-1, 81)
    ax.axis("off")
    ax.set_title(title, fontsize=10, pad=6)
    print(title, routes, check(routes), sum(check(routes)))
    for seq in routes:
        for i, j in zip([0] + seq, seq + [0], strict=True):
            a, b = points[i], points[j]
            ax.plot([a[0], b[0]], [a[1], b[1]], lw=1, color="#2a4652", zorder=1)
            x, y = [0.46 * u + 0.54 * v for u, v in zip(a, b, strict=True)]
            ax.annotate(
                "",
                xy=(x, y),
                xytext=a,
                arrowprops=dict(
                    arrowstyle="-|>",
                    color="#2a4652",
                    lw=0.95,
                    mutation_scale=8,
                    shrinkA=0,
                    shrinkB=0,
                ),
                zorder=2,
            )
    for k, (x, y) in enumerate(points):
        ax.scatter(
            x,
            y,
            s=133,
            marker="o" if k else "s",
            edgecolor="#20313c",
            facecolor="white" if k else "#20313c",
            lw=0.86,
            zorder=4,
        )
        ax.text(
            x,
            y,
            str(k),
            ha="center",
            va="center",
            fontsize=8 if k != 10 else 7.2,
            color="#132129" if k else "white",
            zorder=5,
        )
    cost = check(routes)
    ax.text(
        0.5,
        -0.055,
        " + ".join(map(str, cost)) + " = " + str(sum(cost)),
        transform=ax.transAxes,
        ha="center",
        va="top",
        fontsize=10,
    )
fig.savefig(
    sys.argv[1] if len(sys.argv) > 1 else "r1g3_routes_13.pdf",
    metadata={"CreationDate": None, "ModDate": None},
)
plt.close(fig)
