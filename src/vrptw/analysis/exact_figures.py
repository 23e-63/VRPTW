"""Audited diagnostics. Figures never invoke a solver."""

import json
import math
from pathlib import Path
from statistics import mean, median

from vrptw.experiment.audit import validate_batch_dir

from .exact_progress import ALGORITHMS

SCALES = (10, 25, 50, 100)
DP, CP, INK, GRID = "#004672", "#B54D00", "#182735", "#D9E0E5"


def _timing(plt, times):
    from matplotlib.ticker import NullLocator

    fig, (ax, box) = plt.subplots(1, 2, figsize=(7.4, 3.42), sharey=True)
    fig.subplots_adjust(left=0.115, right=0.985, bottom=0.185, top=0.79, wspace=0.16)
    observed = [t for k, pair in times.items() if k[0] in SCALES for t in pair]
    for panel, title in [(ax, "(a) 平均求解耗时"), (box, "(b) 单次观测与分布")]:
        panel.set_title(title, loc="left", pad=7)
        panel.set_yscale("log")
        panel.set_ylim(min(0.0009, min(observed) / 2), max(230, max(observed) * 2))
        panel.set_yticks([0.001, 0.01, 0.1, 1, 10, 100], ["0.001", "0.01", "0.1", "1", "10", "100"])
        panel.yaxis.set_minor_locator(NullLocator())
        panel.set_xlabel("客户数量 n")
        panel.grid(axis="y", color=GRID, lw=0.65)
        for side in ("bottom", "left"):
            panel.spines[side].set_visible(True)
            panel.spines[side].set_color("#63737E")
            panel.spines[side].set_linewidth(0.65)
        panel.tick_params(length=2.5)
        panel.set_axisbelow(True)
    ax.set_ylabel("求解耗时 / s（以 10 为底）")
    # Numeric scale for the line plot; evenly spaced categories for the paired boxes.
    ax.set_xticks(SCALES)
    ax.set_xlim(-5, 116)
    box.set_xlim(-0.48, 3.48)
    box.set_xticks(range(4), list(map(str, SCALES)))
    for j, (name, c, marker, style) in enumerate(
        [("项目 DP", DP, "o", "-"), ("CP-SAT", CP, "s", "--")]
    ):
        groups = [[v[j] for k, v in times.items() if k[0] == n] for n in SCALES]
        means = list(map(mean, groups))
        ax.plot(
            SCALES, means, color=c, marker=marker, ls=style, lw=1.8, ms=6, mec="white", label=name
        )
        for i, (n, t) in enumerate(zip(SCALES, means, strict=True)):
            above = (i == 0) != bool(j)
            ax.annotate(
                f"{t:.4f}",
                (n, t),
                xytext=((-2, -4 if j else 6, 4, 0)[i], 11 if above else -8),
                textcoords="offset points",
                color=c,
                ha="center",
                va="bottom" if above else "top",
            )
        # Offset only the horizontal coordinate; each dot keeps its observed duration.
        centers = [i + (-0.21 if not j else 0.21) for i in range(len(SCALES))]
        for center, values in zip(centers, groups, strict=True):
            # Separate observations horizontally while preserving their actual wall time.
            offsets = [
                center - 0.176 + 0.196 * k / max(1, len(values) - 1) for k in range(len(values))
            ]
            box.scatter(
                offsets,
                values,
                marker=marker,
                s=8,
                alpha=0.52,
                facecolors=c,
                linewidths=0,
                zorder=3,
            )
        box.boxplot(
            groups,
            positions=[x + 0.115 for x in centers],
            widths=0.115,
            patch_artist=True,
            manage_ticks=False,
            whis=1.5,
            showfliers=False,
            boxprops=dict(edgecolor=c, facecolor=c + "28", linewidth=1.1),
            capprops=dict(color=c),
            whiskerprops=dict(color=c, linestyle=style),
            medianprops=dict(color=INK, linewidth=1.55),
        )
    fig.legend(loc="upper center", ncol=2, frameon=False, bbox_to_anchor=(0.5, 1.02))
    return fig


def _convergence(plt, curves):
    """Show only observed incumbent events, ending at first attainment."""
    from matplotlib.ticker import MaxNLocator

    fig, axes = plt.subplots(2, 2, figsize=(7.4, 4.52))
    fig.subplots_adjust(left=0.103, right=0.973, top=0.853, bottom=0.122, hspace=0.55, wspace=0.25)
    for letter, ax, n in zip("abcd", axes.flat, SCALES, strict=True):
        name = min(k[1] for k in curves if k[0] == n)
        series = [curves[n, name, 0, alg] for alg in ALGORITHMS]
        optimum = series[0][-1][1]
        high = max(s[0][1] for s in series)
        extent = max(s[-1][0] for s in series) * 1000
        pad = max(1, high - optimum) * 0.15
        ax.set_xlim(0, max(0.001, extent * 1.085))
        ax.set_ylim(optimum - pad, high + pad)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=5, steps=[1, 2, 2.5, 5, 10]))
        ticks = MaxNLocator(nbins=4, integer=True).tick_values(optimum, high)
        middle = [v for v in ticks if optimum + pad < v < high - pad]
        ax.set_yticks(sorted({optimum, high, *middle}))
        ax.set_axisbelow(True)
        ax.grid(axis="y", color=GRID, lw=0.6)
        ax.axhline(optimum, lw=0.9, color="#73818C", zorder=1)
        ax.set_title(f"({letter})  {name} · {n} 客户", loc="left", pad=5)
        ax.set_title(f"$Z^* = {optimum}$", loc="right", fontsize=10, pad=5)
        for points, label, color, marker, style in zip(
            series, ("项目 DP", "CP-SAT"), (DP, CP), ("o", "s"), ("-", "--"), strict=True
        ):
            ax.step(
                [t * 1000 for t, _ in points],
                [z for _, z in points],
                where="post",
                color=color,
                marker=marker,
                ms=5.2,
                mec="white",
                mew=0.55,
                lw=1.55,
                linestyle=style,
                label=label,
            )
            # Label small improvements that would otherwise be hard to read at print size.
            first = points[0][1]
            if 0 < first - optimum < pad:
                ax.annotate(
                    str(first),
                    (points[0][0] * 1000, first),
                    xytext=(0, 6),
                    textcoords="offset points",
                    color=color,
                    fontsize=9,
                    ha="center",
                )
    fig.legend(
        *axes[0, 0].get_legend_handles_labels(),
        loc="upper center",
        frameon=False,
        ncol=2,
        bbox_to_anchor=(0.5, 1.011),
    )
    fig.supylabel("当前最短总距离", x=0.009, fontsize=10)
    fig.supxlabel("自求解开始的时间 / ms", y=0.009, fontsize=10)
    return fig


def _gap_matrix(plt, gaps):
    """Print every cell, retaining unproved matches and missing solutions."""
    names = sorted({key[1] for key in gaps})
    fig, ax = plt.subplots(figsize=(7.4, 3.05))
    fig.subplots_adjust(left=0.015, right=0.985, top=0.96, bottom=0.12)
    ax.set(xlim=(-2.65, len(names) + 0.9), ylim=(7.7, -1.55))
    ax.axis("off")

    def label(x, y, text, **kw):
        ax.text(x, y, text, ha="center", va="center", **kw)

    for j, title in enumerate(["算法", "客户数", *names, "有解数"]):
        label(j - 2 if j else -2.05, -0.99, title, fontsize=9.3)
    for i, n in enumerate(SCALES):
        y = 2 * i
        label(-1, y + 0.5, str(n), fontsize=10.5)
        ax.axhline(y - 0.5, color=GRID, lw=0.8)
        for k, (alg, title, color) in enumerate(
            zip(ALGORITHMS, ("DP", "CP-SAT"), (DP, CP), strict=True)
        ):
            label(-2.05, y + k, title, color=color, fontsize=9.3)
            solved = 0
            for j, name in enumerate(names):
                gap, status = gaps[n, name, alg]
                if gap is None:
                    text, fill, ink = "—", "#F1F3F5", "#52616D"
                elif gap == 0:
                    text = "0*" if status == "OPTIMAL" else "0"
                    fill, ink = "#D8E8F1", INK
                else:
                    text = f"{gap:.2f}" if gap >= 0.005 else "<0.01"
                    fill, ink = "#8B3800", "white"
                ax.add_patch(
                    plt.Rectangle(
                        (j - 0.49, y + k - 0.47), 0.98, 0.94, facecolor=fill, edgecolor="none"
                    )
                )
                label(j, y + k, text, color=ink, fontsize=9.4)
                solved += gap is not None
            label(len(names), y + k, f"{solved}/{len(names)}", fontsize=9.3)
    ax.axhline(7.5, color=GRID, lw=0.8)
    fig.text(
        0.5,
        0.042,
        "10 ms 预算下的差距（%）     0*  已证最优     0  达到最优值但未证优     —  未返回可行解",
        ha="center",
        fontsize=9.6,
    )
    return fig


def _text_color(rgb):
    """Choose black or white by relative luminance (contrast ratio >= 4.5)."""
    linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb[:3]]
    luminance = sum(v * w for v, w in zip(linear, (0.2126, 0.7152, 0.0722), strict=True))
    return "black" if (luminance + 0.05) / 0.05 >= 1.05 / (luminance + 0.05) else "white"


def _ratios(plt, times):
    from matplotlib.cm import ScalarMappable
    from matplotlib.colors import LinearSegmentedColormap, LogNorm

    fig, axes = plt.subplots(1, 2, figsize=(7.4, 3.77), gridspec_kw={"width_ratios": [4, 3]})
    fig.subplots_adjust(left=0.095, right=0.99, top=0.81, bottom=0.225, wspace=0.11)
    names = sorted({key[1] for key in times})
    prefix = tuple(sorted({key[0] for key in times} - set(SCALES)))
    ratios = {}
    for n in (*SCALES, *prefix):
        for name in names:
            a, b = zip(*(times[k] for k in times if k[:2] == (n, name)), strict=True)
            ratios[n, name] = median(b) / median(a)
    # One common logarithmic scale with a neutral point at parity, including future batches.
    ticks = [0.2, 0.5, 1, 2, 5, 10, 20, 50]
    if min(ratios.values()) < ticks[0]:
        ticks.insert(0, 10 ** math.floor(math.log10(min(ratios.values()))))
    if max(ratios.values()) > ticks[-1]:
        ticks.append(10 ** math.ceil(math.log10(max(ratios.values()))))
    norm = LogNorm(ticks[0], ticks[-1])
    cmap = LinearSegmentedColormap.from_list(
        "ratio", [(0, CP), (float(norm(1)), "#FAFAF8"), (1, DP)]
    )
    for ax, ns, title in zip(
        axes,
        [SCALES, prefix],
        ["(a) 标准算例：CP-SAT / 项目 DP", "(b) 前缀：基础 DP / 优化 DP"],
        strict=True,
    ):
        ax.set_title(title, loc="left", pad=8)
        ax.set(xlim=(-0.5, len(ns) - 0.5), ylim=(len(names) - 0.5, -0.5))
        ax.set_xticks(range(len(ns)), [f"$n={n}$" for n in ns])
        ax.xaxis.tick_top()
        ax.set_yticks(range(len(names)), names if ns == SCALES else [""] * len(names))
        for i, name in enumerate(names):
            for j, n in enumerate(ns):
                ratio = ratios[n, name]
                color = cmap(norm(ratio))
                ax.add_patch(plt.Rectangle((j - 0.5, i - 0.5), 1, 1, fc=color, ec="white", lw=1.4))
                ax.text(j, i, f"{ratio:.2f}", ha="center", va="center", color=_text_color(color))
    bar = fig.colorbar(
        ScalarMappable(norm=norm, cmap=cmap),
        cax=fig.add_axes([0.21, 0.147, 0.58, 0.034]),
        orientation="horizontal",
        ticks=ticks,
        format="%g",
    )
    bar.solids.set_rasterized(False)  # Keep the gradient vectorized in the PDF.
    bar.minorticks_off()
    bar.outline.set_visible(False)
    bar.ax.axvline(1, color=INK, lw=1.1)
    bar.set_label("耗时中位数之比（对数色标）", labelpad=1)
    fig.text(0.18, 0.145, "对照组更快", ha="right", va="center", color=CP)
    fig.text(0.82, 0.145, "项目 DP 更快", ha="left", va="center", color=DP)
    return fig


def export_exact_figures(batch: Path, publish: bool = False) -> Path:
    """Per-scale times, one point per run, irrespective of proof status."""
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    if not validate_batch_dir(batch).passed:
        raise ValueError("Invalid batch")
    rows = list(map(json.loads, (batch / "runs.jsonl").read_text().splitlines()))
    times: dict[tuple[int, str, int], dict[str, float]] = {}
    for row in rows:
        key = (row["scale"], row["instance_id"], row["repeat_idx"])
        group = times.setdefault(key, {})
        if row["algorithm"] in group:
            raise ValueError("Duplicate solver row")
        group[row["algorithm"]] = row["solve_time_sec"]
    if {k[0] for k in times} != set(SCALES) or any(
        set(g) != set(ALGORITHMS) for g in times.values()
    ):
        raise ValueError("Expected complete four-scale paired timings")
    dest = batch / "figures"
    dest.mkdir(exist_ok=True)
    fig = _timing(plt, {k: tuple(group[a] for a in ALGORITHMS) for k, group in times.items()})
    try:
        fig.savefig(dest / "timing.pdf")
        if publish:
            import shutil

            shutil.copyfile(dest / "timing.pdf", "report/figures/exact/timing.pdf")
    finally:
        plt.close(fig)
    return dest
