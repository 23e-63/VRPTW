"""Rebuild the chapter's vector figures from verified study exports, without solving."""

import json
from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

from vrptw.core.data_loader import sha256

T = Path("results/tuning/aco_r1g3_final")
E = Path("results/evaluation/aco_r1g3")
OUT = Path("report/figures/aco")
V = E / "validation"
A = E / "ablation"
INK = "#151515"
COLORS = [INK, "#545454", "#888888"]
SIZES = [10, 25, 50, 100]


def verify():
    for root, manifest, key in [
        (T, "provenance/replacement_manifest.json", "sha256"),
        (E, "provenance/audit.json", "hashes"),
    ]:
        files = json.loads((root / manifest).read_text(encoding="utf-8"))[key]
        for path, digest in files.items():
            if sha256(root / path) != digest:
                raise ValueError(path)


def save(fig, name, output):
    fig.savefig(
        output / (name + ".pdf"),
        bbox_inches="tight",
        pad_inches=0.04,
        metadata={"CreationDate": None, "ModDate": None},
    )
    plt.close(fig)


def route(V, output):
    name = "R1G3TEST010001A01"
    runs = pd.read_csv(V / "summary/all_runs.csv")
    row = runs[(runs.instance_id == name) & (runs.variant == "ib") & (runs.seed == 42)].iloc[0]
    routes = json.loads(row.routes)
    instance = json.loads(Path(f"data/processed/test/n10/{name}.json").read_text(encoding="utf-8"))
    points = instance["nodes"]
    xy = np.array([[n["x"], n["y"]] for n in points])
    fig, (ax, tw) = plt.subplots(
        1, 2, figsize=(6.12, 2.78), gridspec_kw={"width_ratios": [1, 1.38]}
    )
    fig.subplots_adjust(wspace=0.36)
    ax.set_aspect("equal")
    ax.set(xlim=(0, 60), ylim=(0, 70), xticks=[0, 20, 40, 60], yticks=[0, 20, 40, 60])
    ax.set_title("(a)  车辆行驶路线", loc="left")
    tw.set_title("(b)  各客户的时间窗与服务开始时刻", loc="left")
    ids = []
    distance = 0
    for k, rt in enumerate(routes):
        t = 0
        for u, v in zip([0, *rt], [*rt, 0], strict=True):
            x, y = xy[u], xy[v]
            ax.plot(*np.array([x, y]).T, ls=["-", "--", ":"][k], c=COLORS[k], lw=1.1)
            ax.annotate(
                "",
                xy=x + 0.61 * (y - x),
                xytext=x + 0.36 * (y - x),
                arrowprops=dict(
                    arrowstyle="-|>",
                    color=COLORS[k],
                    lw=0.85,
                    shrinkA=0,
                    shrinkB=0,
                    mutation_scale=8,
                ),
            )
            d = instance["distance_matrix_int"][u][v]
            distance += d
            n = points[v]
            a, b = n["ready_time_int"], n["due_date_int"]
            start = max(a, t + d)
            if start > b:
                raise ValueError(v)
            t = start + n["service_time_int"]
            if v:
                pos = len(ids)
                ids.append(str(v))
                tw.plot([a, b], [pos, pos], c="#b9b9b9", lw=3.6, solid_capstyle="butt")
                tw.scatter(start, pos, color=INK, s=11, zorder=5)
                tw.text(b + 6, pos, str(start), va="center", fontsize=7.7)
        if k < 2:
            tw.axhline(len(ids) - 0.5, c="#dbdbdb", lw=0.55)
    if distance != row.objective_int:
        raise ValueError("route length")
    for j, (x, y) in enumerate(xy):
        ax.scatter(
            x,
            y,
            marker="o" if j else "s",
            s=16 if j else 30,
            facecolor="white" if j else INK,
            edgecolor=INK,
            zorder=4,
        )
        off = {
            0: (6, 1),
            2: (-9, 3),
            3: (4, 1),
            8: (-9, 0),
            10: (-8, -9),
            6: (5, -5),
            1: (4, -6),
        }
        ax.annotate(
            str(j) if j else "仓库",
            (x, y),
            textcoords="offset points",
            xytext=off.get(j, (4, 3)),
            fontsize=8.3,
            zorder=5,
            bbox={"fc": "white", "ec": "none", "pad": 0.25} if j == 6 else None,
        )
    tw.set(
        yticks=range(10),
        yticklabels=ids,
        ylim=(9.6, -0.6),
        xlim=(0, 185),
        xticks=[0, 40, 80, 120, 160],
        xlabel="时刻",
    )
    tw.set_ylabel("客户\n编号", rotation=0, labelpad=12, va="center")
    save(fig, "route", output)


def screening(T, output):
    df = pd.read_csv(T / "summary/parameter_results.csv").query("stage==1")
    effects = pd.read_csv(T / "figures/02_main_effects.csv")
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(6.08, 2.5))
    fig.subplots_adjust(wspace=0.55)
    ax.set_title("(a)  其他参数相同时的得分差", loc="left")
    bx.set_title("(b)  不同蒸发率下的平均配对得分", loc="left")
    sub = effects[effects.level != effects.reference]
    if len(sub) != 7:
        raise ValueError("screening levels changed")
    ax.axvline(0, ls=":", c="#777777", lw=0.7)
    for j, r in enumerate(sub.itertuples()):
        ax.plot([r.score_effect_low, r.score_effect_high], [j, j], c=INK, lw=0.95)
        ax.plot(r.score_effect, j, "o", c=INK, ms=3.4)
    ax.set(
        yticks=range(7),
        yticklabels=[
            "IB − GB",
            "MMAS − GB",
            "α  1.5 − 1",
            "β  4 − 2",
            "γ  1 − 0",
            "ρ  0.2 − 0.1",
            "ρ  0.3 − 0.1",
        ],
        ylim=(6.7, -0.65),
        xlabel="得分差及 95% 区间",
    )
    for k, (name, ls) in enumerate([("mmas", "o-"), ("ib_aco", "s--"), ("gb_aco", "^:")]):
        s = df[df.strategy == name].groupby("evaporation_rate").score.mean()
        bx.plot(s.index, s, ls, c=COLORS[k], mfc="white", ms=4, label=name.split("_")[0].upper())
    bx.set(xticks=[0.1, 0.2, 0.3], xlabel="蒸发率 ρ", ylim=(0.3, 0.785))
    bx.legend(loc="upper center", ncol=3, handlelength=1.3, columnspacing=0.9, handletextpad=0.4)
    save(fig, "screening", output)


def progression(T, output):
    """Follow each retained configuration through the archived stage rankings."""
    df = pd.read_csv(T / "summary/parameter_results.csv")
    stages = [df.loc[df.stage == n].reset_index(drop=True) for n in (1, 2, 3)]
    initial, second, final = stages
    if [len(p) for p in stages] != [72, 12, 5] or any(
        not p.variant.is_unique or not p.score.is_monotonic_decreasing for p in stages
    ):
        raise ValueError("Unexpected or unsorted tuning results")
    short = initial.strategy.map({"ib_aco": "IB", "gb_aco": "GB", "mmas": "MMAS"})
    labels = dict(
        zip(
            initial.variant,
            short + "-" + (initial.groupby("strategy").cumcount() + 1).astype(str),
            strict=True,
        )
    )
    winner = json.loads((T / "summary/selection.json").read_text(encoding="utf-8"))["selected"]
    promoted = set(second.variant)
    finalists = set(final.variant)
    if not finalists <= promoted <= set(initial.variant) or winner not in finalists:
        raise ValueError("Inconsistent promotion lists")
    fig, ax = plt.subplots(figsize=(6.14, 2.77))
    fig.subplots_adjust(left=0, bottom=0, right=1, top=1)
    ax.set(xlim=(0, 1), ylim=(-0.65, 13.25))
    ax.axis("off")
    lefts = [0, 0.393, 0.781]
    widths = [0.173, 0.173, 0.219]
    locations = []
    for n, group in enumerate(stages):
        x, w = lefts[n], widths[n]
        title = ["初筛总排名", "复筛总排名", "决赛排名"][n]
        ax.text(
            x + w / 2, 12.78, f"{title}（{len(group)} 组）", ha="center", va="center", fontsize=9
        )
        ax.plot([x, x + w], [12.06, 12.06], lw=0.7, color=INK)
        ranks = [(i + 1, k) for i, k in enumerate(group.variant) if k in promoted]
        positions = {}
        for pos, (rank, key) in enumerate(ranks):
            y = 11.25 - pos * (1 if n < 2 else 2.4)
            positions[key] = y
            color = INK if key in finalists else "#686868"
            if key == winner:
                ax.add_patch(
                    plt.Rectangle((x, y - 0.45), w, 0.9, facecolor="0.9", edgecolor="none")
                )
            ax.text(x + 0.037, y, str(rank), ha="right", va="center", color=color, fontsize=8.5)
            ax.text(
                x + 0.056,
                y,
                labels[key],
                va="center",
                color=color,
                fontsize=8.5,
                weight="bold" if key == winner else "normal",
            )
            if n == 2:
                ax.text(x + w - 0.005, y, f"C{rank}", va="center", ha="right", fontsize=8.4)
        locations.append(positions)
    for n in (0, 1):
        for k, y in locations[n + 1].items():
            x0, x1 = lefts[n] + widths[n] + 0.006, lefts[n + 1] - 0.006
            end = locations[n][k]
            color, lw, z = (
                (INK, 1.55, 4)
                if k == winner
                else (("0.36", 0.85, 3) if k in finalists else ("0.72", 0.65, 2))
            )
            ax.plot(
                [x0, x1],
                [end, y],
                color=color,
                lw=lw,
                zorder=z,
                ls="-" if k in finalists else "--",
                marker="o",
                ms=2.4,
            )
    save(fig, "progression", output)


def finalists(T, output):
    df = pd.read_csv(T / "figures/06_convergence.csv")
    scores = pd.read_csv(T / "stage_3/ranking.csv")
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(6.08, 2.46))
    fig.subplots_adjust(wspace=0.4)
    ax.set_title("(a)  决赛配对得分", loc="left")
    ax.axvline(0.5, ls=":", c=".55", lw=0.7)
    for j, r in enumerate(scores.itertuples()):
        ax.plot([r.score_low, r.score_high], [j, j], c=INK)
        ax.plot(r.score, j, "o", ms=4, c=INK)
    ax.set(
        yticks=range(5),
        yticklabels=[f"C{i}" for i in range(1, 6)],
        ylim=(4.6, -0.6),
        xlabel="配对得分及 95% 区间",
        xlim=(0, 1),
    )
    bx.set_title("(b)  历史最短距离的均值", loc="left")
    for k in [0, 3]:
        s = df[df.variant == scores.variant.iloc[k]]
        bx.plot(
            s.seconds,
            s.distance,
            "o-" if k == 0 else "s--",
            ms=3,
            mfc="white",
            c=INK if k == 0 else ".4",
            label="C1  MMAS" if k == 0 else "C4  IB",
        )
    bx.set(xscale="log", xlabel="运行时间（秒，对数刻度）")
    bx.set_xticks([0.5, 1, 2, 5, 10, 20, 60], ["0.5", "1", "2", "5", "10", "20", "60"])
    bx.minorticks_off()
    bx.legend(loc="upper right", ncol=2, columnspacing=0.7, handlelength=1.4)
    save(fig, "finalists", output)


def validation(V, output):
    comp = pd.read_csv(V / "summary/comparison.csv")
    df = pd.read_csv(V / "summary/instance_summary.csv")
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(6.5, 2.55))
    fig.subplots_adjust(wspace=0.3)
    ax.set_title("(a)  MMAS 相对 IB 的改善率", loc="left")
    ax.axvline(0, color=".35", ls="--", lw=0.7)
    for j, r in enumerate(comp.itertuples()):
        ax.plot([r.gain_pct_low, r.gain_pct_high], [j, j], lw=1, c=INK)
        ax.plot(r.gain_pct, j, "D" if j == 4 else "o", c=INK, ms=3.5)
    ax.set(
        yticks=range(5),
        yticklabels=[*(f"{n} 客户" for n in SIZES), "总体"],
        ylim=(4.55, -0.55),
        xlabel="改善率及 95% 区间（%）",
        xticks=[-20, -15, -10, -5, 0, 5],
    )
    bx.set_title("(b)  相对已证最优值的距离超额（%）", loc="left")
    for j, name in enumerate(["ib", "mmas"]):
        data = [df[(df.variant == name) & (df.scale == n)].gap_pct for n in SIZES]
        bp = bx.boxplot(
            data,
            positions=np.arange(4) + 0.18 * (2 * j - 1),
            widths=0.30,
            manage_ticks=False,
            patch_artist=True,
            medianprops=dict(color="black"),
            flierprops=dict(marker=".", ms=3),
        )
        for x in bp["boxes"]:
            x.set_facecolor("white" if j == 0 else ".65")
        bp["boxes"][0].set_label(name.upper())
    bx.legend(loc="upper left")
    bx.set(xticks=range(4), xticklabels=SIZES, xlabel="客户数")
    save(fig, "validation", output)


def ablation(A, output):
    df = pd.read_csv(A / "figures/11_convergence.csv")
    fig, axes = plt.subplots(2, 2, figsize=(6.12, 3.86))
    fig.subplots_adjust(hspace=0.50, wspace=0.34, bottom=0.2)
    for j, (n, ax) in enumerate(zip(SIZES, axes.flat, strict=True)):
        ax.set_title(f"({'abcd'[j]})  {n} 客户组的平均距离", loc="left")
        for k, name in enumerate(["fixed", "ib", "mmas"]):
            s = df[(df.variant == name) & (df.scale == n)]
            ax.plot(
                s.iteration,
                s.distance,
                ls=[":", "-", "--"][k],
                color=[".4", "black", ".42"][k],
                label=["固定信息素", "IB", "MMAS"][k],
                lw=1.2,
            )
        ax.set(xticks=[1, 50, 100, 150, 200], xlim=(1, 200))
        if j >= 2:
            ax.set_xlabel("完整迭代轮数")
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="lower center", ncol=3)
    save(fig, "ablation", output)


def budget_comparison(V, A, output):
    """Compare only the shared instance/seed pairs, with IB as both denominators."""
    keys = ["scale", "instance_id", "seed"]
    matches = pd.read_csv(V / "summary/pairs.csv")[keys + ["mmas_gain_pct"]]
    fixed = pd.read_csv(A / "summary/pairs.csv")
    fixed = fixed.loc[fixed.seed.isin(matches.seed.unique()), keys + ["ib", "mmas"]]
    matched = matches.merge(fixed, on=keys, validate="one_to_one")
    if len(matched) != 240 or not matched.groupby(keys[:2]).size().eq(3).all():
        raise ValueError("Expected three shared seed pairs on each of 80 instances")
    if set(matches.seed) != {42, 43, 44} or not matched.groupby("scale").size().eq(60).all():
        raise ValueError("Expected 20 cases with seeds 42, 43, 44 per scale")
    matched["attempt_gain"] = 100 * (matched.ib - matched.mmas) / matched.ib
    data = matched.groupby(keys[:2])[["attempt_gain", "mmas_gain_pct"]].mean()
    fig, axes = plt.subplots(2, 2, figsize=(6.15, 4.05), sharex=True, sharey="row")
    fig.subplots_adjust(hspace=0.44, wspace=0.13, bottom=0.19)
    x = np.arange(1, 21)
    for j, (n, ax) in enumerate(zip(SIZES, axes.flat, strict=True)):
        d = data.loc[n].sort_index()
        ax.axhline(0, ls="--", lw=0.7, color=".38")
        ax.vlines(x, d.attempt_gain, d.mmas_gain_pct, lw=0.85, color=".60")
        ax.plot(
            x, d.attempt_gain, "s", ms=3.1, mfc="white", mec=".35", label="固定 2 000 次构造尝试"
        )
        ax.plot(x, d.mmas_gain_pct, "o", ms=3.1, color=INK, label="按规模限时")
        ax.set_title(f"({'abcd'[j]})  {n} 客户组的改善率（%）", loc="left")
        ax.set(xlim=(0, 21), xticks=[1, 5, 10, 15, 20])
        if j >= 2:
            ax.set_xlabel("算例序号")
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="lower center", ncol=2)
    save(fig, "budgets", output)


def chinese_font():
    fonts = font_manager.get_font_names()
    options = [
        "PingFang SC",
        "Heiti SC",
        "Songti SC",
        "Microsoft YaHei",
        "Noto Sans CJK SC",
        "SimHei",
    ]
    font = next((f for f in options if f in fonts), None)
    return font


def render_paper(tuning=T, validation_root=V, ablation_root=A, output=OUT):
    font = chinese_font()
    if not font:
        raise RuntimeError("Install Noto Sans CJK SC or PingFang SC for Chinese figures")
    mpl.rcParams.update(
        {
            "font.family": ["DejaVu Sans", font],
            "font.size": 8.6,
            "axes.titlesize": 9.2,
            "axes.titlepad": 6,
            "axes.linewidth": 0.6,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
            "legend.fontsize": 7.8,
            "pdf.fonttype": 42,
            "lines.linewidth": 1.1,
        }
    )
    output.mkdir(exist_ok=True, parents=True)
    route(validation_root, output)
    screening(tuning, output)
    progression(tuning, output)
    finalists(tuning, output)
    validation(validation_root, output)
    ablation(ablation_root, output)
    budget_comparison(validation_root, ablation_root, output)


if __name__ == "__main__":
    verify()
    render_paper()
