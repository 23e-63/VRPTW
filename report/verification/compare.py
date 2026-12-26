"""Rebuild the primary comparison figure and check the printed data in tables 8 and 9."""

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
    body = tex.split(r"\label{" + label)[1].split(r"\midrule")[1].split(r"\bottomrule")[0]
    for line in body.strip().splitlines():
        line = line.replace(r"\,", "").replace(r"\textbf", "").replace("{", "").replace("}", "")
        yield [s.strip() for s in line.strip().rstrip("\\").split("&")]


quality = list(data_rows("tab:common:cross}"))
counts = list(data_rows("tab:common:hits}"))
assert len(quality) == len(counts) == 4
values = {}
for n in (10, 25, 50, 100):
    records = [r for r in x if int(r["scale"]) == n and r["algorithm"] == "exact_dp"]
    assert len(records) == 20 and all(
        r["optimal"] == "True" and r["objective_int"] == r["best_bound_int"] for r in records
    )
    opt = {r["instance_id"]: int(r["objective_int"]) for r in records}
    init = {r["instance_id"]: int(r["init_objective_int"]) for r in h if r["instance_id"] in opt}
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
    print(n, "IR", mean(opt.values()), median(float(r["solve_time_sec"]) for r in records))
    for name, c, k in [("local", H, 1), ("MMAS", A, 3), ("LNS", L, 3)]:
        assert set(c) == set(opt) and all(len(v) == k and min(v) >= opt[i] for i, v in c.items())
        values[n, name] = [100 * (mean(c[i]) / opt[i] - 1) for i in sorted(opt)]
        print(
            name,
            "mean,excess,hits,strictly shortest,lower vs init",
            round(mean(mean(v) for v in c.values()), 2),
            round(mean(100 * (mean(c[i]) / opt[i] - 1) for i in opt), 2),
            sum(v.count(opt[i]) for i, v in c.items()),
            sum(all(mean(c[i]) < mean(d[i]) for d in (H, A, L) if c is not d) for i in opt),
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
        hits.append(f"{sum(v.count(opt[i]) for i, v in c.items())}/{sum(map(len, c.values()))}")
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
    import matplotlib as mpl

    mpl.use("Agg")
    import sys

    import matplotlib.pyplot as plt

    from vrptw.analysis.study_figures import figure_fonts

    mpl.rcParams.update(
        {"font.family": figure_fonts(), "font.size": 9, "axes.unicode_minus": False}
    )
    fig, panels = plt.subplots(2, 2, figsize=(7.15, 4.55), sharey=True)
    fig.subplots_adjust(left=0.052, right=0.99, bottom=0.088, top=0.93, hspace=0.55, wspace=0.1)
    for ax, n in zip(panels.flat, (10, 25, 50, 100), strict=True):
        ax.set_title(f"{n} 客户组", fontsize=10, pad=3)
        ax.spines[:].set_visible(False)
        ax.set_axisbelow(True)
        ax.set(xlim=(-0.56, 2.5), ylim=(-2.5, 45))
        ax.set_yticks([0, 10, 20, 30, 40], ["0", "10%", "20%", "30%", "40%"])
        ax.grid(axis="y", lw=0.5, color="0.82")
        ax.axhline(0, color="0.45", lw=0.75)
        ax.tick_params(length=0, pad=2)
        labels = []
        for j, (key, name) in enumerate(
            [("local", "局部搜索"), ("MMAS", "蚁群"), ("LNS", "大邻域搜索")]
        ):
            ys = values[n, key]
            assert len(ys) == 20 and max(ys) < 45
            xs = [j - 0.30 + k * 0.039 for k in range(20)]
            ax.scatter(xs, ys, s=7, c="#455764", edgecolor="white", lw=0.28, zorder=3)
            ax.scatter(
                [j - 0.42],
                [mean(ys)],
                s=26,
                c="#101010",
                marker="D",
                edgecolor="white",
                lw=0.28,
                zorder=4,
            )
            labels.append(f"{name}  {mean(ys):.2f}%")
            if n == 10 and key != "MMAS":
                ax.annotate(
                    "第 13 例",
                    xy=(xs[12], ys[12]),
                    xytext=(xs[12] - 0.17, ys[12] + 4.9),
                    fontsize=7.5,
                    ha="center",
                    bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.25},
                    arrowprops={
                        "arrowstyle": "-",
                        "lw": 0.55,
                        "color": "0.35",
                        "shrinkB": 2.8,
                        "shrinkA": 0.5,
                    },
                )
        ax.set_xticks([0, 1, 2], labels, fontsize=8.5)
    fig.savefig(
        sys.argv[1] if len(sys.argv) > 1 else "r1g3_primary.pdf",
        metadata={"CreationDate": None, "ModDate": None},
    )
    plt.close(fig)
