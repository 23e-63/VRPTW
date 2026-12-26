"""Plot per-instance excesses after independently checking all 16 nonexact table cells.

From the repository root run
  PYTHONPATH=src python scripts/cross_algorithm_figure.py
The inputs are archived runs. This script never invokes a solver.
"""

from __future__ import annotations

import argparse
from fractions import Fraction
from pathlib import Path
from statistics import mean

from vrptw.analysis import cross_algorithm as ca

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "report/figures/common/r1g3_cross_excess.pdf"
CONFIGS = dict(ca.METHODS[2:])
Series = dict[tuple[int, str], list[float]]


def series(root: Path) -> Series:
    """Use exact rational sums and verify the printed means, including their row order."""
    ca.main(["--root", str(root), "--check"])
    optima, sizes, _ = ca.load_exact(root)
    runs = {**ca.load_heuristic(root), **ca.load_lns(root), **ca.load_aco(root)}
    table = root / "report/src/tables/common/r1g3_cross_algorithm.tex"
    rows = [line.split(" & ") for line in table.read_text(encoding="utf8").splitlines()]
    result: Series = {}
    for key, label in CONFIGS.items():
        (row,) = [cells for cells in rows if cells[0] == label]
        for col, n in enumerate(ca.SCALES):
            ids = sorted(i for i, size in sizes.items() if size == n)
            points = []
            for i in ids:
                distances = [r.objective_int for r in runs[key][i]]
                reference = optima[i] * len(distances)
                points.append(Fraction(100 * (sum(distances) - reference), reference))
            printed = row[3 * col + 3].rstrip(" \\")
            value = float(mean(points))
            if len(points) != 20 or f"{value:.2f}" != printed:
                raise ValueError(f"{label} n={n}: {len(points)} maps, {value} vs {printed}")
            result[n, key] = [float(x) for x in points]
    return result


def draw(data: Series, output: Path) -> None:
    import matplotlib as mpl

    mpl.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    from vrptw.analysis.study_figures import figure_fonts

    fonts = figure_fonts()
    if len(fonts) < 2:
        raise RuntimeError("Install a Chinese font such as Noto Sans CJK SC to redraw the figure")
    mpl.rcParams.update({"font.family": fonts, "font.size": 9, "axes.unicode_minus": False})
    fig, axes = plt.subplots(2, 2, figsize=(7.5, 4.72), sharey=True)
    fig.subplots_adjust(left=0.092, right=0.997, bottom=0.105, top=0.858, wspace=0.09, hspace=0.57)
    fig.text(0.015, 0.483, "相对 IR 已证最优值的距离超额（%）", rotation=90, va="center")
    dots = Line2D([], [], ls="", marker="o", color="0.32", ms=2.4)
    avg = Line2D([], [], ls="", marker="D", color="black", ms=4)
    fig.legend(
        [dots, avg],
        ["单图均值（图内按种子平均）", "20 张图的等权均值（数值列于下方）"],
        loc="upper center",
        ncols=2,
        frameon=False,
        handletextpad=0.15,
    )
    for ax, n in zip(axes.flat, ca.SCALES, strict=True):
        ax.set_title(f"{n} 客户", fontsize=10, pad=2)
        ax.set_axisbelow(True)
        ax.grid(axis="y", lw=0.48, color="0.81")
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, pad=2, labelsize=8.7)
        ax.set_yticks(range(0, 41, 10))
        ax.set(xlim=(-0.51, 3.51), ylim=(-2, 45))
        labels = []
        for j, (key, label) in enumerate(CONFIGS.items()):
            values = data[n, key]
            # All methods use the same instance order. Keep repeated zeros distinguishable.
            xs = [j - 0.295 + k * 0.037 for k in range(20)]
            ax.scatter(xs, values, s=3.4, color="0.32", linewidths=0)
            ax.scatter(j - 0.39, mean(values), s=19, color="black", marker="D", linewidths=0)
            labels.append(f"{label}\n{mean(values):.2f}")
        ax.set_xticks(range(4), labels)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, metadata={"CreationDate": None, "ModDate": None, "Title": "R1G3 excess"})
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT)
    parser.add_argument("--check", action="store_true", help="check the data without rendering")
    args = parser.parse_args()
    data = series(ROOT)
    print(f"Verified {sum(map(len, data.values()))} per-map points and {len(data)} means")
    if not args.check:
        draw(data, args.output)


if __name__ == "__main__":
    main()
