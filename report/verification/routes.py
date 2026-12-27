"""Compare the routes of four methods, separating shared and unique segment lengths."""

import csv
import json
import math
import sys
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Polygon, Rectangle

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
    return [
        r["routes"]
        for r in rows
        if r["instance_id"] == name and r["variant"] == variant
    ]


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
assert ls[2] == [5, 3] and opt[0] == [2, 3] and d[5][3] == 51 and d[2][3] == 20


def route_legs(routes):
    """Keep actual directions. Ignore direction only to identify equal-length roads."""
    legs = [(u, v) for seq in routes for u, v in zip([0] + seq, seq + [0], strict=True)]
    assert all(d[u][v] == d[v][u] for u, v in legs)
    assert len(legs) == len({edge(u, v) for u, v in legs}) == 13
    return legs


def edge(u, v):
    return min(u, v), max(u, v)


legs_a, legs_b = route_legs(ls), route_legs(opt)
shared = {edge(*e) for e in legs_a} & {edge(*e) for e in legs_b}
assert len(shared) == 6 and set(legs_a) & set(legs_b) == {(3, 0)}
common = sum(d[u][v] for u, v in shared)
unique = [
    sum(d[u][v] for u, v in legs if edge(u, v) not in shared)
    for legs in [legs_a, legs_b]
]
assert common == 155 and unique == [234, 138]
print("Common segments (undirected):", sorted(shared), common, "Unique:", unique)

settings = {
    "font.family": figure_fonts(),
    "font.size": 9.5,
    "pdf.fonttype": 42,
    "axes.unicode_minus": False,
    "savefig.bbox": None,
    "savefig.facecolor": "white",
    "savefig.transparent": False,
}
# Use physical points for symbol sizes and an identical isotropic scale in both panels.
width, height = 6.4 * 36, 3.09 * 72
cx = width / 2
xy = [(cx + (x - 35.5) * 2.32, 111.5 + (y - 40) * 2.32) for x, y in points]
ink = "#26323B"
grey = "#898E93"
orange, blue = "#BA5500", "#145989"
dashes = (0, (3.8, 2.1))


def arc(ax, u, v, accent):
    """Separate the arrowhead from nodes, crossings and nearby return legs."""
    x, y = xy[u]
    dx, dy = xy[v][0] - x, xy[v][1] - y
    length = math.hypot(dx, dy)
    ux, uy = dx / length, dy / length
    focus = v == 3
    is_common = edge(u, v) in shared
    color, style, lw = (grey, dashes, 1.0) if is_common else (accent, "-", 1.55)
    ax.plot([x, x + dx], [y, y + dy], color=color, ls=style, lw=lw, zorder=1)
    t = {
        (0, 6): 0.50,
        (4, 0): 0.30,
        (10, 4): 0.43,
        (0, 8): 0.48,
        (3, 0): 0.39,
        (10, 0): 0.36,
        (0, 9): 0.58,
    }.get((u, v), 0.5)
    size = min(6.6 if focus else 5.4, length - 13.1)
    tip = t * length + size / 2
    wings = [(tip, 0), (tip - size, size * 0.49), (tip - size, -size * 0.49)]
    vertices = [(x + a * ux - b * uy, y + a * uy + b * ux) for a, b in wings]
    ax.add_patch(Polygon(vertices, facecolor=color, edgecolor="none", zorder=2))
    if focus:
        ax.text(
            x + dx / 2 + 8,
            y + dy / 2 + 2,
            "弧长",
            va="center",
            color=ink,
            fontsize=9.3,
        )
        ax.text(
            x + dx / 2 + 29,
            y + dy / 2 + 2,
            str(d[u][v]),
            va="center",
            color=ink,
            fontsize=9.7,
            weight="bold",
            fontfamily="DejaVu Sans",
        )


def node(ax, k):
    x, y = xy[k]
    if k:
        ax.add_patch(
            Circle(
                (x, y),
                7.2 if k == 10 else 6.15,
                ec=ink,
                fc="white",
                lw=0.95,
                zorder=3,
            )
        )
    else:
        ax.add_patch(Rectangle((x - 6.6, y - 6.6), 13.2, 13.2, color=ink, zorder=3))
    ax.text(
        x,
        y,
        str(k),
        ha="center",
        va="center",
        fontsize=8.9 if k != 10 else 8.0,
        color=ink if k else "white",
        zorder=4,
    )


def distance_key(ax, difference, color):
    """Show the common component and the length unique to this solution."""
    y = 9.5

    def label(x, message, bold=False):
        style = {"fontfamily": "DejaVu Sans", "weight": "bold"} if bold else {}
        ax.text(
            cx + x,
            y,
            str(message),
            va="center",
            ha="center",
            color=ink,
            fontsize=10.0 if bold else 9.4,
            **style,
        )

    ax.plot([cx - 88, cx - 71], [y, y], ls=dashes, lw=1, color=grey)
    label(-58, "共同")
    label(-36, common)
    label(-18, "+")
    ax.plot([cx - 9, cx + 7], [y, y], lw=1.55, color=color)
    label(21, "独有")
    label(44, difference, bold=True)
    label(62, "=")
    label(81, common + difference, bold=True)


with mpl.rc_context(settings):
    fig, axes = plt.subplots(1, 2, figsize=(6.4, 3.09))
    fig.subplots_adjust(left=0, right=1, bottom=0, top=1, wspace=0)
    for ax, legs, routes, distance, color, title in zip(
        axes,
        [legs_a, legs_b],
        [ls, opt],
        unique,
        [orange, blue],
        ["(a) 局部搜索与大邻域搜索", "(b) 整数路线搜索与蚁群算法"],
        strict=True,
    ):
        ax.set(xlim=(0, width), ylim=(0, height), aspect="equal")
        ax.axis("off")
        ax.text(
            cx, height - 9, title, fontsize=10.0, color=ink, ha="center", va="center"
        )
        costs = check(routes)
        assert common + distance == sum(costs)
        print(title, routes, costs, sum(costs))
        for u, v in legs:
            arc(ax, u, v, color)
        for k in range(len(xy)):
            node(ax, k)
        distance_key(ax, distance, color)
    fig.text(
        0.5, 0.811, "独有路段长度差", fontsize=9.0, color=ink, ha="center", va="center"
    )
    fig.text(
        0.5,
        0.75,
        f"{unique[0]} − {unique[1]} = {unique[0] - unique[1]}",
        color=ink,
        fontsize=9.5,
        ha="center",
        va="center",
        weight="bold",
        fontfamily="DejaVu Sans",
    )
    fig.savefig(
        sys.argv[1] if len(sys.argv) > 1 else "r1g3_routes_13.pdf",
        metadata={"CreationDate": None, "ModDate": None},
    )
    plt.close(fig)
