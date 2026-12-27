"""Rebuild the primary comparison figure and check the distance and hit-count tables."""

import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

root = Path("results/published")


def read(p):
    with (root / p).open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


h = read("heuristic/r1g3_independent_test/insertion_vs_ls.csv")
lns_records = read("lns/test-shared-init/runs.csv")
a = read("aco/summary/all_runs.csv")
x = read("exact/test/runs.csv")


def data_rows(label):
    tex = Path("report/src/sections/06_benchmark.tex").read_text()
    body = (
        tex.split(r"\label{" + label)[1].split(r"\midrule")[1].split(r"\bottomrule")[0]
    )
    for line in body.strip().splitlines():
        line = (
            line.replace(r"\,", "")
            .replace(r"\textbf", "")
            .replace("{", "")
            .replace("}", "")
        )
        yield [s.strip() for s in line.strip().rstrip("\\").split("&")]


quality = list(data_rows("tab:common:cross}"))
counts = list(data_rows("tab:common:hits}"))
assert len(quality) == len(counts) == 4
values = {}
for n in (10, 25, 50, 100):
    records = [r for r in x if int(r["scale"]) == n and r["algorithm"] == "exact_dp"]
    assert len(records) == 20 and all(
        r["optimal"] == "True" and r["objective_int"] == r["best_bound_int"]
        for r in records
    )
    opt = {r["instance_id"]: int(r["objective_int"]) for r in records}
    init = {
        r["instance_id"]: int(r["init_objective_int"])
        for r in h
        if r["instance_id"] in opt
    }
    H, A, L = [defaultdict(list) for _ in range(3)]
    for r in h:
        i = r["instance_id"]
        if i in opt:
            H[i].append(int(r["final_objective_int"]))
    for r in a:
        i = r["instance_id"]
        if i in opt and r["variant"] == "mmas":
            A[i].append(int(float(r["objective_int"])))
    for r in lns_records:
        i = r["instance_id"]
        if i in opt:
            assert int(r["initial_objective_int"]) == init[i]
            L[i].append(int(r["objective_int"]))
    print(
        n, "IR", mean(opt.values()), median(float(r["solve_time_sec"]) for r in records)
    )
    for name, c, k in [("local", H, 1), ("MMAS", A, 3), ("LNS", L, 3)]:
        assert set(c) == set(opt) and all(
            len(v) == k and min(v) >= opt[i] for i, v in c.items()
        )
        values[n, name] = [100 * (mean(c[i]) / opt[i] - 1) for i in sorted(opt)]
        print(
            name,
            "mean,excess,hits,strictly shortest,lower vs init",
            round(mean(mean(v) for v in c.values()), 2),
            round(mean(100 * (mean(c[i]) / opt[i] - 1) for i in opt), 2),
            sum(v.count(opt[i]) for i, v in c.items()),
            sum(
                all(mean(c[i]) < mean(d[i]) for d in (H, A, L) if c is not d)
                for i in opt
            ),
            sum(mean(c[i]) < init[i] for i in opt),
        )
    idx = (10, 25, 50, 100).index(n)
    row = [str(n), f"{mean(opt.values()):.2f}"]
    hits = [str(n), "20/20"]
    for c in [H, A, L]:
        row.extend(
            [
                f"{mean(mean(v) for v in c.values()):.2f}",
                f"{mean(100 * (mean(c[i]) / opt[i] - 1) for i in opt):.2f}",
            ]
        )
        hits.append(
            f"{sum(v.count(opt[i]) for i, v in c.items())}/{sum(map(len, c.values()))}"
        )
    assert quality[idx] == row, (quality[idx], row)
    assert counts[idx] == hits, (counts[idx], hits)
    pairs = [3 * H[i][0] - sum(L[i]) for i in opt]
    print(
        "LNS vs local wins/ties/losses",
        sum(d > 0 for d in pairs),
        pairs.count(0),
        sum(d < 0 for d in pairs),
        "mean advantage",
        round(mean(pairs) / 3, 2),
    )
    print(
        "local vs MMAS wins ties",
        sum(3 * H[i][0] < sum(A[i]) for i in opt),
        sum(3 * H[i][0] == sum(A[i]) for i in opt),
    )

if __name__ == "__main__":
    import sys

    import matplotlib as mpl

    mpl.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    from vrptw.analysis.study_figures import figure_fonts

    # Portable subset of K-Dense scientific-visualization v1.4 default print settings.
    settings = {
        "axes.grid": False,
        "figure.dpi": 100,
        "figure.facecolor": "white",
        "font.size": 8,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "savefig.bbox": "standard",
        "savefig.dpi": 300,
        "savefig.facecolor": "white",
        "savefig.transparent": False,
    }
    settings.update({"font.family": figure_fonts(), "axes.unicode_minus": False})
    ink = "#26323B"
    methods = [
        ("local", "局部搜索", "#145989"),
        ("MMAS", "MMAS", "#BA5500"),
        ("LNS", "LNS", "#004138"),
    ]

    with mpl.rc_context(settings):
        fig = plt.figure(figsize=(6.30, 3.83))
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set(xlim=(-14, 65), ylim=(13.85, -1.81))
        ax.set_axis_off()

        def text_at(x, y, s, fg=ink, sz=8.7, ha="center", bold=False):
            ax.text(
                x,
                y,
                s,
                color=fg,
                va="center",
                ha=ha,
                fontsize=sz,
                fontfamily="DejaVu Sans" if bold else figure_fonts(),
                fontweight="bold" if bold else "normal",
            )

        for x, th in [
            (-10.65, "客户数"),
            (-4.65, "方法"),
            (22.5, "距离超额（%）"),
            (51.3, "均值（%）"),
            (60.5, "中位数（%）"),
        ]:
            text_at(x, -1.43, th)
        axis_max = 45
        for c in range(0, axis_max + 1, 5):
            ax.vlines(
                c,
                -0.47,
                13.65,
                color="#667A87"
                if c == 0
                else "#CAD6DD"
                if c % 10 == 0 or c == axis_max
                else "#E3E9ED",
                lw=0.55 if c % 10 == 0 or c == axis_max else 0.39,
                zorder=0,
            )
            text_at(c, -0.82, str(c), sz=8)
        for line in [-0.47, 3.09, 6.67, 10.25, 13.65]:
            ax.hlines(line, -13.8, 64.9, lw=0.58, color="#B9C5CC")
        for i, n in enumerate((10, 25, 50, 100)):
            first = 0.27 + 3.58 * i
            text_at(-10.65, first + 1, str(n), sz=10.1, bold=True)
            for j, (name, label, color) in enumerate(methods):
                v = values[n, name]
                assert len(v) == 20 and 0 <= min(v) <= max(v) <= axis_max
                y = first + j
                text_at(-4.65, y, label, fg=color, sz=8.65)
                lo, q1, med, q3, hi = np.quantile(
                    v, [0, 0.25, 0.5, 0.75, 1], method="linear"
                )
                avg = mean(v)
                # The top strip represents individual observations; equal observations coincide.
                ax.vlines(v, y - 0.35, y - 0.15, lw=0.77, color=color, zorder=3)
                ax.hlines(y + 0.085, lo, hi, lw=0.85, color=color)
                ax.hlines(y + 0.085, q1, q3, lw=4.2, color=color)
                ax.scatter(
                    [avg],
                    [y + 0.085],
                    s=23,
                    marker="D",
                    facecolor=ink,
                    edgecolor="white",
                    lw=0.66,
                    zorder=5,
                )
                text_at(54.3, y, f"{avg:.2f}", fg=color, sz=8.9, ha="right", bold=True)
                text_at(63.35, y, f"{med:.2f}", sz=8.9, ha="right")
                if i == 0 and j != 1:
                    assert hi == v[12]
                    ax.text(
                        hi + 0.84,
                        y - 0.03,
                        "第 13 例",
                        va="center",
                        ha="left",
                        fontsize=7.9,
                        color=ink,
                        bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.32},
                    )
        fig.savefig(
            sys.argv[1] if len(sys.argv) > 1 else "r1g3_primary.pdf",
            metadata={"CreationDate": None, "ModDate": None},
        )
        plt.close(fig)
