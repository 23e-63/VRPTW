"""Plot and check the archived mean incumbent distances from 200 complete ACO rounds."""

import csv
import math
import sys
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt

from vrptw.analysis.study_figures import figure_fonts

SOURCE = Path("results/published/ablations/aco/figures/11_convergence.csv")
SCALES = (10, 25, 50, 100)
ROUNDS = range(1, 201)
STYLES = {
    "fixed": ("固定信息素", "#26323B", (0, (0.4, 2.55))),
    "ib": ("IB", "#145989", "-"),
    "mmas": ("MMAS", "#BA5500", (0, (4.0, 2.5))),
}
LIMITS = {
    10: ((278, 325), (280, 300, 320)),
    25: ((510, 706), (520, 570, 620, 670)),
    50: ((865, 1290), (900, 1000, 1100, 1200)),
    100: ((1500, 2320), (1600, 1800, 2000, 2200)),
}
INK = "#26323B"
AXIS = "#7A8793"
GRID = "#D7DFE5"


def read_series():
    series = {(n, name): {} for n in SCALES for name in STYLES}
    with SOURCE.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = int(row["scale"]), row["variant"]
            h = int(row["iteration"])
            observations = series[key]
            if h in observations or h not in ROUNDS:
                raise ValueError(f"Duplicate or invalid round {h} for {key}")
            if (
                any(
                    int(row[field]) != 100
                    for field in ("feasible_runs", "completed_runs")
                )
                or int(row["maps"]) != 20
            ):
                raise ValueError(f"Unexpected sample size for {key} at {h}")
            observations[h] = float(row["distance"])
    for key, observations in series.items():
        if set(observations) != set(ROUNDS):
            raise ValueError(f"Missing rounds for {key}")
        low, high = LIMITS[key[0]][0]
        for h in ROUNDS:
            value = observations[h]
            if (
                not low < value < high
                or value > observations.get(h - 1, math.inf) + 1e-9
            ):
                raise ValueError(f"Invalid incumbent mean for {key} at {h}")
    return series


def check_claims(series):
    ib, mmas = series[100, "ib"], series[100, "mmas"]
    # IB briefly led at round 2. The statement concerns the final sustained lead.
    first = 1 + max(h for h in ROUNDS if ib[h] >= mmas[h])
    checks = (
        ib[10] - mmas[10],
        mmas[200] - ib[200],
        ib[100] - ib[200],
        mmas[100] - mmas[200],
    )
    if first != 44 or tuple(round(x, 2) for x in checks) != (
        28.51,
        326.08,
        57.75,
        26.67,
    ):
        raise ValueError(
            f"Unexpected crossover or distance differences: {first}, {checks}"
        )
    print(
        f"{len(series) * len(ROUNDS)} values checked. IB leads continuously from round {first}."
    )
    print(
        "Round 10 (IB - MMAS), round 200 (MMAS - IB), reductions after round 100 (IB, MMAS):",
        *(f"{v:.2f}" for v in checks),
    )
    return first


def draw_curve(ax, series, n, variant):
    label, color, line_style = STYLES[variant]
    values = [series[n, variant][h] for h in ROUNDS]
    (line,) = ax.plot(
        ROUNDS,
        values,
        label=label,
        color=color,
        linestyle=line_style,
        linewidth={"ib": 1.42, "fixed": 1.0, "mmas": 1.18}[variant],
        dash_capstyle="round" if variant == "fixed" else "butt",
        solid_capstyle="round",
    )
    return line


def style_axes(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set(color=AXIS, linewidth=0.55)
    ax.tick_params(
        width=0.55,
        length=2.4,
        pad=2.0,
        color=AXIS,
        labelcolor=INK,
        labelsize=8.4,
    )
    ax.set_axisbelow(True)
    ax.grid(axis="y", color=GRID, linewidth=0.5)


def difference_axis(ax, series, first):
    # The same 100 paired runs contribute to both means at every iteration.
    ib, mmas = series[100, "ib"], series[100, "mmas"]
    gap = [mmas[h] - ib[h] for h in ROUNDS]
    if not -180 < min(gap) < 0 < max(gap) < 370:
        raise ValueError("Difference outside the plotted interval")
    style_axes(ax)
    ax.set(
        xlim=(0, 201), ylim=(-180, 370), xticks=[1, 25, 50, 75, 100, 125, 150, 175, 200]
    )
    ax.set_yticks([-100, 0, 150, 300], ["−100", "0", "+150", "+300"])
    ax.set_title(
        "(e)  100 客户组平均距离差（MMAS − IB）", loc="left", fontsize=9.4, pad=5
    )
    ax.set_title(
        "正值表示 IB 更短，负值表示 MMAS 更短", loc="right", fontsize=8.5, pad=5
    )
    ax.fill_between(
        ROUNDS,
        gap,
        0,
        where=[v >= 0 for v in gap],
        facecolor="#E6EFF6",
        linewidth=0,
        interpolate=True,
    )
    ax.fill_between(
        ROUNDS,
        gap,
        0,
        where=[v <= 0 for v in gap],
        facecolor="#FCE9DD",
        linewidth=0,
        interpolate=True,
    )
    ax.axhline(0, lw=0.85, color="#68737E")
    ax.plot(ROUNDS, gap, color=INK, lw=1.2)
    for h, position, label, align in (
        (10, (6, 210), f"第 10 轮  {gap[9]:.2f}".replace("-", "−"), "left"),
        (first, (59, -95), f"第 {first} 轮起持续为正", "left"),
        (200, (194, 152), f"第 200 轮  {gap[-1]:+.2f}", "right"),
    ):
        ax.scatter(
            h,
            gap[h - 1],
            s=18,
            color=INK,
            edgecolors="white",
            linewidth=0.6,
            clip_on=False,
            zorder=4,
        )
        ax.annotate(
            label,
            xy=(h, gap[h - 1]),
            xytext=position,
            ha=align,
            va="center",
            fontsize=8.5,
            arrowprops={
                "arrowstyle": "-",
                "lw": 0.72,
                "color": INK,
                "shrinkB": 2.8,
                "relpos": (0.07 if align == "left" else 0.96, 0.5),
            },
        )


def render(output):
    series = read_series()
    first = check_claims(series)
    style = {
        "font.family": figure_fonts(),
        "font.size": 9,
        "text.color": INK,
        "axes.titlecolor": INK,
        "axes.unicode_minus": True,
        "pdf.fonttype": 42,
        "path.simplify": False,
        "savefig.bbox": None,
    }
    with mpl.rc_context(style):
        fig = plt.figure(figsize=(6.30, 4.80), facecolor="white")
        grid = fig.add_gridspec(
            3,
            2,
            height_ratios=(1, 1, 0.805),
            left=0.103,
            right=0.972,
            top=0.885,
            bottom=0.093,
            wspace=0.235,
            hspace=0.52,
        )
        for i, n in enumerate(SCALES):
            ax = fig.add_subplot(grid[i // 2, i % 2])
            style_axes(ax)
            limits, ticks = LIMITS[n]
            ax.set(
                xlim=(0, 201), ylim=limits, xticks=[1, 50, 100, 150, 200], yticks=ticks
            )
            ax.set_title(f"({'abcd'[i]})  {n} 客户组", fontsize=9.7, pad=4)
            lines = [draw_curve(ax, series, n, variant) for variant in STYLES]
        difference_axis(fig.add_subplot(grid[2, :]), series, first)
        fig.legend(
            handles=lines,
            loc="center",
            bbox_to_anchor=(0.53, 0.964),
            frameon=False,
            handlelength=3.2,
            handletextpad=0.55,
            columnspacing=2.5,
            ncols=3,
            fontsize=9.5,
        )
        fig.text(
            0.019,
            0.627,
            "平均历史最短距离",
            fontsize=9.5,
            rotation=90,
            va="center",
            ha="center",
        )
        fig.text(0.538, 0.023, "完整迭代轮数", fontsize=9.5, va="center", ha="center")
        fig.savefig(
            output, metadata={"CreationDate": None, "ModDate": None}, facecolor="white"
        )
        plt.close(fig)


if __name__ == "__main__":
    render(Path(sys.argv[1]))
