"""Publication figures for a complete C1 timing batch. Never invoke a solver."""

import csv
import json
import math
import shutil
from collections import defaultdict
from pathlib import Path
from statistics import mean, median, stdev

from .exact_progress import ALGORITHMS, improvement_series, short_budget_gaps
from .exact_routes import route_figures

SCALES = (10, 25, 50, 100)
PREFIX = (11, 12, 13)
NAMES = [f"C10{i}" for i in range(1, 10)]
DP, CP, INK, GRID = "#004672", "#B54D00", "#182735", "#D9E0E5"


def _read(batch):
    """Rebuild the sample grid from runs, not from rounded report tables."""
    samples = defaultdict(dict)
    runs = {}
    for line in (batch / "runs.jsonl").read_text().splitlines():
        r = json.loads(line)
        k = r["scale"], r["instance_id"], r["repeat_idx"]
        alg = r["algorithm"]
        if (
            alg in samples[k]
            or r["status"] != "OPTIMAL"
            or r["seed"] != 42
            or r["best_bound_int"] != r["objective_int"]
            or not r["validation"]["is_feasible"]
            or not r["validation"]["objective_matches_reported"]
        ):
            raise ValueError(f"Invalid timing run: {k}/{alg}")
        samples[k][alg] = r
    expected = {(n, name, i) for n in SCALES for name in NAMES for i in range(5)}
    if samples.keys() != expected:
        raise ValueError("Expected the complete four-scale C1 timing grid")
    with Path("data/reference/c1_exact_objectives.csv").open() as f:
        ref = {
            (int(r["scale"]), r["instance_id"]): int(r["objective_int"]) for r in csv.DictReader(f)
        }
    times = {}
    for k, pair in samples.items():
        if pair.keys() != {"exact_dp", "exact_cpsat"} or any(
            r["objective_int"] != ref[k[:2]] for r in pair.values()
        ):
            raise ValueError(f"Unverified pair: {k}")
        runs[k] = pair["exact_dp"]
        times[k] = tuple(pair[a]["solve_time_sec"] for a in ("exact_dp", "exact_cpsat"))
    with (batch / "prefix_timings.csv").open() as f:
        for row in csv.DictReader(f):
            k = (int(row["scale"]), row["instance_id"], int(row["repeat_idx"]))
            if k in times or k[0] not in PREFIX:
                raise ValueError(f"Invalid prefix record: {k}")
            times[k] = float(row["dp_s"]), float(row["baseline_s"])
    if times.keys() != expected | {
        (n, name, i) for n in PREFIX for name in NAMES for i in range(5)
    }:
        raise ValueError("Incomplete prefix grid")
    if not all(math.isfinite(t) and t > 0 for pair in times.values() for t in pair):
        raise ValueError("Expected finite positive timings")
    return runs, times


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
            # 17 is coprime to the 45 samples in each group, so all x positions differ.
            offsets = [
                center - 0.176 + 0.196 * ((k * 17) % len(values)) / (len(values) - 1)
                for k in range(len(values))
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
        series = [curves[n, "C104", 0, alg] for alg in ALGORITHMS]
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
        ax.set_title(f"({letter})  C104 · {n} 客户", loc="left", pad=5)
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
    fig, ax = plt.subplots(figsize=(7.4, 3.05))
    fig.subplots_adjust(left=0.015, right=0.985, top=0.96, bottom=0.12)
    ax.set(xlim=(-2.65, 9.9), ylim=(7.7, -1.55))
    ax.axis("off")

    def label(x, y, text, **kw):
        ax.text(x, y, text, ha="center", va="center", **kw)

    for j, title in enumerate(["算法", "客户数", *NAMES, "有解数"]):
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
            for j, name in enumerate(NAMES):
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
            label(9, y + k, f"{solved}/9", fontsize=9.3)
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
    ratios = {}
    for n in (*SCALES, *PREFIX):
        for name in NAMES:
            a, b = zip(*(times[n, name, k] for k in range(5)), strict=True)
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
        [SCALES, PREFIX],
        ["(a) 标准算例：CP-SAT / 项目 DP", "(b) 前缀：基础 DP / 优化 DP"],
        strict=True,
    ):
        ax.set_title(title, loc="left", pad=8)
        ax.set(xlim=(-0.5, len(ns) - 0.5), ylim=(8.5, -0.5))
        ax.set_xticks(range(len(ns)), [f"$n={n}$" for n in ns])
        ax.xaxis.tick_top()
        ax.set_yticks(range(9), NAMES if ns == SCALES else [""] * 9)
        for i, name in enumerate(NAMES):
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


def _flow(plt):
    fig, ax = plt.subplots(figsize=(7.4, 3.32))
    fig.subplots_adjust(left=0.006, right=0.994, top=0.995, bottom=0.005)
    ax.set(xlim=(0, 3), ylim=(0, 6))
    ax.axis("off")
    lanes = [
        (
            "(a) 基础 DP  |  n = 10",
            "扩展可行单车标签",
            "Pareto 支配剪枝",
            "保留各子集最短路线",
            "集合划分 DP 求最优覆盖",
        ),
        (
            "(b) 优化 DP  |  n > 10",
            "地理分组构造初始列",
            "求解受限对偶问题",
            "定价并补充负约化成本列",
            "按目标筛选路线并做划分 DP",
        ),
        (
            "(c) 独立 CP-SAT  |  全部规模",
            "建立弧变量与多回路模型",
            "施加载重与时间窗约束",
            "限制车辆数与返仓时间",
            "在完整模型上求解并证优",
        ),
    ]

    def block(x, y, w, h, fc, txt, tc=INK):
        ax.add_patch(plt.Rectangle((x - w / 2, y - h / 2), w, h, fc=fc))
        ax.text(x, y, txt, ha="center", va="center", color=tc)

    block(
        1.5,
        5.70,
        2.96,
        0.54,
        "#E8EEF3",
        "统一输入：整数距离矩阵、时间窗、服务时间、需求量与车队约束",
    )
    block(
        1.5,
        0.31,
        2.96,
        0.57,
        INK,
        "独立复核：路线可行，双方均证优，整数目标与各自下界一致",
        "white",
    )
    for i, lane in enumerate(lanes):
        c = DP if i < 2 else CP
        x = i + 0.5
        arrow = dict(arrowstyle="-|>", lw=1.05, color=c, shrinkA=0, shrinkB=0, mutation_scale=9)
        ax.annotate("", (x, 5.12), (x, 5.42), arrowprops=arrow)
        block(x, 4.85, 0.96, 0.53, c, lane[0], "white")
        for j, step in enumerate(lane[1:]):
            y = 4.22 - j * 0.945
            block(x, y, 0.96, 0.63, c + "0E", step)
            ax.annotate("", (x, y - 0.63), (x, y - 0.32), arrowprops=arrow)
    # Negative reduced costs trigger a new dual solve, not a premature proof.
    ax.annotate(
        "",
        (1.89, 3.275),
        (1.89, 2.33),
        arrowprops={**arrow, "color": DP, "connectionstyle": "bar,fraction=.35"},
    )
    return fig


def _table(path, header, rows, group_header=None):
    def line(cells):
        return " & ".join(map(str, cells)) + r" \\"

    body = [
        r"\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}l" + "r" * (len(header) - 1) + "@{}}",
        r"\toprule",
        *([line(group_header), r"\cmidrule(lr){2-4}\cmidrule(lr){5-7}"] if group_header else []),
        line(header),
        r"\midrule",
        *map(line, rows),
        r"\bottomrule",
        r"\end{tabular*}",
    ]
    path.write_text("\n".join(body) + "\n")


def _tables(dest, runs, times):
    _table(
        dest / "objectives.tex",
        ["算例", *[f"$n={n}$" for n in SCALES]],
        [[name, *[runs[n, name, 0]["objective_int"] for n in SCALES]] for name in NAMES],
    )
    timing, pricing = [], []
    for n in SCALES:
        a, b = zip(*(v for k, v in times.items() if k[0] == n), strict=True)
        timing.append(
            [
                n,
                *[f"{op(ts):.4f}" for ts in (a, b) for op in (mean, median, stdev)],
                f"{mean(b) / mean(a):.2f}",
            ]
        )
        if n > 10:
            meta = [r["metadata"] for k, r in runs.items() if k[0] == n]
            pricing.append(
                [
                    n,
                    *[
                        f"{mean(m[key] for m in meta):.2f}"
                        for key in ("pricing_rounds", "eligible", "partition_states")
                    ],
                    sum(m["seed_cost"] == m["proved_bound"] for m in meta),
                    sum(math.ceil(m["lower_milli"] / 1000) == m["proved_bound"] for m in meta),
                ]
            )
    _table(
        dest / "timing.tex",
        ["", "均值", "中位数", "标准差", "均值", "中位数", "标准差", ""],
        timing,
        group_header=[
            r"\multirow{2}{*}{客户数 $n$}",
            r"\multicolumn{3}{c}{DP 耗时 / s}",
            r"\multicolumn{3}{c}{CP-SAT 耗时 / s}",
            r"\multirow{2}{*}{平均耗时比}",
        ],
    )
    _table(
        dest / "pricing.tex",
        [
            "客户数 $n$",
            "平均定价轮数",
            "平均候选路线数",
            "平均划分状态数",
            "初解最优次数",
            "下界紧致次数",
        ],
        pricing,
    )


def export_exact_figures(batch: Path, publish: bool = False) -> Path:
    import matplotlib as mpl
    from matplotlib import font_manager
    from matplotlib import pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    runs, times = _read(batch)
    curves = improvement_series(batch, runs)
    gaps = short_budget_gaps(batch, runs)
    dest = batch / "figures"
    dest.mkdir(exist_ok=True)
    families = {f.name for f in font_manager.fontManager.ttflist}
    font = next(
        (
            f
            for f in (
                "Heiti SC",
                "Noto Sans CJK SC",
                "Source Han Sans SC",
                "Microsoft YaHei",
                "SimHei",
                "WenQuanYi Zen Hei",
                "Arial Unicode MS",
            )
            if f in families
        ),
        None,
    )
    if not font:
        raise RuntimeError("Install a Chinese font such as Noto Sans CJK SC")

    def figures():
        yield "method", _flow(plt)
        yield "timing", _timing(plt, times)
        yield "convergence", _convergence(plt, curves)
        yield "gaps", _gap_matrix(plt, gaps)
        yield "ratios", _ratios(plt, times)
        yield from route_figures(plt, batch, runs, SCALES, dest)

    metadata = {"CreationDate": None, "Subject": batch.name}
    with (
        mpl.rc_context(
            {
                "font.family": ["DejaVu Sans", font],
                "font.size": 10,
                "figure.facecolor": "white",
                "axes.facecolor": "white",
                "savefig.bbox": "standard",
                "axes.titlesize": 11,
                "pdf.fonttype": 42,
                "text.color": INK,
                "axes.labelcolor": INK,
                "xtick.color": INK,
                "ytick.color": INK,
                "xtick.major.size": 0,
                "ytick.major.size": 0,
                "axes.spines.top": False,
                "axes.spines.right": False,
                "axes.spines.left": False,
                "axes.spines.bottom": False,
            }
        ),
        PdfPages(dest / "C104_atlas.pdf", metadata=metadata) as atlas,
    ):
        for name, fig in figures():
            try:
                if name.startswith("C104_"):
                    atlas.savefig(fig)
                fig.savefig(dest / f"{name}.pdf", metadata=metadata)
                fig.savefig(dest / f"{name}.png", dpi=300)
            finally:
                plt.close(fig)
    _tables(dest, runs, times)
    if publish:
        for folder, files in [
            (
                "report/figures/exact",
                [
                    "method.pdf",
                    "timing.pdf",
                    "ratios.pdf",
                    "routes.pdf",
                    "convergence.pdf",
                    "gaps.pdf",
                ],
            ),
            ("report/src/tables/exact", ["objectives.tex", "timing.tex", "pricing.tex"]),
        ]:
            for filename in files:
                shutil.copyfile(dest / filename, Path(folder) / filename)
    return dest
