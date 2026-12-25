"""Export ACO study tables and figures with batch provenance."""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd  # type: ignore[import-untyped]

from vrptw.experiment.aco_tuning import (
    PROTOCOL,
    batches,
    checked,
    fingerprint,
    lines,
    read,
    save,
    study,
)
from vrptw.experiment.audit import validate_batch_dir

from .aco_ranking import Row, cube, metrics, pairwise, resample
from .aco_statistics import AXES, INTERACTIONS, compare, convergence, effects

COLORS = {"ib_aco": "#23618c", "gb_aco": "#b65316", "mmas": "#14735e"}
GRAY = "#383f46"
STRATEGY = {"ib_aco": "IB", "gb_aco": "GB", "mmas": "MMAS"}
SYMBOL = {
    "strategy": "Strategy",
    "alpha": r"$\alpha$",
    "beta": r"$\beta$",
    "gamma": r"$\gamma$",
    "evaporation_rate": r"$\rho$",
}
# Dimensions in inches match an 80 mm column or the 160 mm report text block.
STYLE: dict = {
    "font.family": "DejaVu Sans",
    "font.size": 8,
    "axes.titlesize": 8,
    "axes.labelsize": 8,
    "xtick.labelsize": 7,
    "ytick.labelsize": 7,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.linewidth": 0.6,
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "axes.edgecolor": GRAY,
    "xtick.major.size": 2.5,
    "ytick.major.size": 2.5,
    "axes.axisbelow": True,
    "legend.frameon": False,
    "legend.fontsize": 7,
    "lines.linewidth": 1.1,
    "lines.markersize": 3.6,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "savefig.facecolor": "white",
    "savefig.pad_inches": 0.04,
}


def panel(ax, letter: str) -> None:
    ax.set_title(f"({letter})", loc="left", fontweight="bold", pad=4)


def export(folder: Path, key: str, fig, rows) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(folder / f"{key}.csv", index=False)
    for ext in ("png", "pdf"):
        fig.savefig(folder / f"{key}.{ext}", bbox_inches="tight", dpi=300)
    plt.close(fig)


def provenance(folder: Path, paths: list[Path], command: str) -> None:
    sources = []
    for path in paths:
        meta = read(path / "run_meta.json")
        sources.append(
            {k: meta[k] for k in ("batch_id", "git_commit", "git_dirty", "dataset_sha256")}
        )
    save(
        folder / "sources.json",
        dict(version=read(PROTOCOL)["version"], command=command, batches=sources),
    )


def plot_screen(
    folder: Path,
    data: np.ndarray,
    names: list[str],
    params: list[Row],
    weights: np.ndarray,
    maps: list[str],
):
    stats = metrics(data)
    fig, ax = plt.subplots(figsize=(3.15, 2.15), layout="constrained")
    groups = []
    samples = []
    for strategy in COLORS:
        idx = [i for i, p in enumerate(params) if p["strategy"] == strategy]
        if idx:
            groups.append(strategy)
            values = stats["rpd"][:, idx].ravel()
            samples.append(values[np.isfinite(values)])
    boxes = ax.boxplot(
        samples,
        patch_artist=True,
        widths=0.48,
        medianprops={"color": GRAY, "linewidth": 1.2},
        flierprops={
            "marker": "o",
            "markersize": 1.5,
            "markeredgewidth": 0.35,
            "markeredgecolor": GRAY,
            "markerfacecolor": "none",
            "alpha": 0.6,
        },
    )
    for box, s in zip(boxes["boxes"], groups, strict=True):
        box.set_facecolor(COLORS[s] + "28")
        box.set_edgecolor(COLORS[s])
    ax.set_xticks(range(1, len(groups) + 1), [STRATEGY[s] for s in groups])
    ax.set_ylabel("Relative deviation (%)")
    export(
        folder,
        "01_strategy",
        fig,
        pd.DataFrame(stats["rpd"], columns=names).assign(instance_id=maps),
    )
    frame = pd.DataFrame(effects(data, params, weights))
    fig, axes = plt.subplots(
        2, 5, figsize=(6.28, 2.95), layout="constrained", sharey="row", sharex="col"
    )
    for col, axis in enumerate(AXES):
        sub = frame[frame.factor == axis]
        if axis == "strategy":
            sub = sub.sort_values(
                "level", key=lambda x: x.map({k: i for i, k in enumerate(STRATEGY)})
            )
        x = np.arange(len(sub))
        for row, key in enumerate(("score", "rpd")):
            ax = axes[row, col]
            ax.vlines(x, sub[key + "_low"], sub[key + "_high"], lw=1.1, color=GRAY)
            ax.plot(x, sub[key], marker="o", ls="none" if col == 0 else "-", color=COLORS["ib_aco"])
            ax.set_xticks(x, [STRATEGY.get(v, v) for v in sub.level], fontsize=6.5)
            ax.set_xlim(-0.38, len(x) - 0.62)
            if row == 0:
                ax.set_title(SYMBOL[axis])
            if col == 0:
                ax.set_ylabel("Paired score" if not row else "RPD (%)")
    export(folder, "02_main_effects", fig, frame[~frame.factor.str.contains(" x ")])
    fig, axes = plt.subplots(2, 3, figsize=(6.28, 3.85), layout="constrained")
    for i, (a, b) in enumerate(INTERACTIONS):
        ax = axes.flat[i]
        panel(ax, "abcde"[i])
        sub = frame[frame.factor == f"{a} x {b}"].copy()
        sub[["a", "b"]] = sub.level.str.split(" / ", expand=True)
        tab = sub.pivot(index="a", columns="b", values="score")
        if a == "strategy":
            tab = tab.reindex([k for k in STRATEGY if k in tab.index])
        values = tab.to_numpy(dtype=float)
        im = ax.imshow(values, vmin=0, vmax=1, cmap="Blues", aspect="auto", interpolation="nearest")
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0)
        ax.set_xticks(range(len(tab.columns)), tab.columns)
        ax.set_yticks(range(len(tab)), [STRATEGY.get(v, v) for v in tab.index])
        ax.set(xlabel=SYMBOL[b], ylabel=SYMBOL[a])
        for (r, c), value in np.ndenumerate(values):
            ax.text(
                c,
                r,
                f"{value:.2f}",
                ha="center",
                va="center",
                fontsize=7,
                color="white" if value > 0.62 else "#122230",
            )
    last = axes.flat[-1]
    last.set_axis_off()
    fig.colorbar(
        im,
        cax=last.inset_axes([0.06, 0.45, 0.86, 0.12]),
        orientation="horizontal",
        ticks=[0, 0.5, 1],
        label="Paired score",
    )
    export(folder, "03_interactions", fig, frame[frame.factor.str.contains(" x ")])


def analyze_study(root: Path) -> None:
    study(root, read(root / "study_config.json"), replay=True)
    render_study(root, root)


def render_study(root: Path, output: Path, *, command: str | None = None) -> None:
    """Use audited batch inputs and recomputed rankings in the output directory."""
    with plt.rc_context(STYLE):
        _study_figures(root, output, command or f'vrptw-analyze-aco --study-dir "{root}"')


def _study_figures(root: Path, output: Path, command: str) -> None:
    spec = read(root / "study_config.json")
    info = read(root / "plan.json")
    candidates = read(root / "candidates.json")
    baseline = info["baseline"]
    folder = output / "figures"
    paths = []
    summary = []
    for number, stage in enumerate(spec["stages"], 1):
        source = output / f"stage_{number}"
        parts = batches(root / source.name)
        paths.extend(parts)
        rows = [r for p in parts for r in lines(p / "runs.jsonl")]
        ranking = read(source / "ranking.json")
        for r in ranking:
            subset = [x for x in rows if x["variant"] == r["variant"]]
            summary.append(
                dict(
                    stage=number,
                    **r,
                    **candidates[r["variant"]],
                    unknown=sum(x["status"] == "UNKNOWN" for x in subset),
                    time_limits=sum(x["stop_reason"] == "TIME_LIMIT" for x in subset),
                    **{
                        k: pd.Series([x["metadata"][k] for x in subset], dtype=float).mean()
                        for k in ("first_feasible_sec", "best_sec", "attempts", "failures")
                    },
                )
            )
        pd.DataFrame(ranking).to_csv(source / "ranking.csv", index=False)
        names = [r["variant"] for r in ranking]
        data = cube(rows, sorted(info["maps"]), names, stage["seeds"])
        pd.DataFrame(pairwise(data).mean(axis=0), index=names, columns=names).to_csv(
            source / "pairwise_comparison.csv"
        )
        if number == 1:
            sel = spec["selection"]
            weights = resample(len(data), sel["bootstrap_reps"], sel["bootstrap_seed"])
            plot_screen(
                folder, data, names, [candidates[k] for k in names], weights, sorted(info["maps"])
            )
    pd.DataFrame(summary).to_csv(output / "summary" / "parameter_results.csv", index=False)
    colors = {k: GRAY if k == baseline else COLORS[candidates[k]["strategy"]] for k in names}
    frame = pd.DataFrame(ranking)
    frame[["variant", "frequency"]].to_csv(source / "bootstrap.csv", index=False)
    labels = {
        k: "Baseline" if k == baseline else f"C{i + 1}  {STRATEGY[candidates[k]['strategy']]}"
        for i, k in enumerate(names)
    }
    frame.insert(0, "label", [labels[k] for k in names])
    y = np.arange(len(names))
    for key, label in (("score", "04_final_score"), ("frequency", "05_bootstrap")):
        fig, ax = plt.subplots(figsize=(3.15, 2.1), layout="constrained")
        ax.set_yticks(y, frame.label)
        ax.set_ylim(len(names) - 0.45, -0.55)
        ax.tick_params(axis="y", length=0)
        ax.spines["left"].set_visible(False)
        ax.grid(axis="x", lw=0.4, color="#dce0e4")
        if key == "score":
            ax.axvline(0.5, ls="--", color="#83898e", lw=0.75)
            ax.hlines(y, frame.score_low, frame.score_high, color=GRAY, lw=1)
            ax.scatter(frame.score, y, s=21, c=[colors[k] for k in names], zorder=3)
            ax.set(xlim=(-0.03, 1.03), xlabel="Paired score (95% CI)")
        else:
            cutoff = 100 * spec["selection"]["min_selection_frequency"]
            ax.barh(y, 100 * frame.frequency, height=0.5, color=[colors[k] for k in names])
            ax.axvline(cutoff, ls="--", color=GRAY, lw=0.85)
            ax.set(xlim=(0, 100), xlabel="Bootstrap selection frequency (%)")
            ax.set_xticks([0, 25, 50, cutoff, 100])
        export(folder, label, fig, frame)
    end = spec["stages"][-1]["budget_sec"]
    points = sorted({x for x in [0.5, 1, 2, 5, 10, 20, 30, 45, end] if x <= end})
    traces = [t for p in parts for t in lines(p / "traces.jsonl")]
    curve = pd.DataFrame(convergence(rows, traces, points))
    curve["label"] = curve.variant.map(labels)
    fig, axes = plt.subplots(1, 2, figsize=(6.28, 2.35))
    fig.subplots_adjust(left=0.10, right=0.98, bottom=0.32, top=0.89, wspace=0.36)
    for col, key in enumerate(("distance", "feasibility")):
        ax = axes[col]
        panel(ax, "ab"[col])
        for i, k in enumerate(names):
            sub = curve[curve.variant == k]
            ax.plot(
                sub.seconds,
                sub[key] * (100 if col else 1),
                color=colors[k],
                label=labels[k],
                marker="o^sDv"[i % 5],
                mfc="white",
                mew=0.8,
                ls=("-", "--", "-.", ":", (0, (5, 2, 1, 2)))[i % 5],
            )
        ax.set(
            xlabel="Time (s)", ylabel="Feasible runs (%)" if col else "Mean distance", xscale="log"
        )
        ticks = [t for t in points if t in (0.5, 1, 2, 5, 10, 20, end)]
        ax.set_xticks(ticks, [f"{t:g}" for t in ticks])
        ax.minorticks_off()
        if col:
            ax.set_ylim(-3, 103)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=len(names))
    export(folder, "06_convergence", fig, curve)
    provenance(folder, paths, command)


def analyze_batch(batch: Path, exact: Path | None = None) -> None:
    with plt.rc_context(STYLE):
        _batch_figures(batch, exact)


def _batch_figures(batch: Path, exact: Path | None) -> None:
    rows = checked(batch, fingerprint())
    meta = read(batch / "run_meta.json")
    cfg = meta["config"]
    ablation = cfg["experiment_name"] == "ablation_aco_pheromone"
    names = [s["variant"] for s in cfg["solvers"]]
    if ablation:
        names = ["fixed_uniform_pheromone", "pheromone_update"]
    if cfg["split"] != "test" or cfg["experiment_name"] not in (
        "ablation_aco_pheromone",
        "test_aco",
    ):
        raise ValueError("Expected verification or pheromone ablation")
    ids = sorted({(r["scale"], r["instance_id"]) for r in rows})
    if [n for n, _ in ids] != [n for n in (10, 25, 50, 100) for _ in range(20)] or len(
        meta["inputs"]
    ) != 80:
        raise ValueError("Incomplete independent test")
    seeds = cfg["execution"]["stochastic_seeds"]
    data = cube(rows, [m for _, m in ids], names, seeds)
    folder = batch / "figures"
    folder.mkdir(exist_ok=True)
    paths = [batch]
    command = f'vrptw-analyze-aco --batch-dir "{batch}"'
    opt = {}
    if exact:
        if (
            not validate_batch_dir(exact).passed
            or read(exact / "run_meta.json")["dataset_sha256"] != meta["dataset_sha256"]
        ):
            raise ValueError("Exact batch audit or dataset mismatch")
        for r in lines(exact / "runs.jsonl"):
            if r["algorithm"] in ("exact_dp", "exact_cpsat") and r["status"] == "OPTIMAL":
                opt[r["instance_id"]] = r["objective_int"]
        paths.append(exact)
        command += f' --exact-batch "{exact}"'
    proto = read(PROTOCOL)
    comparisons = compare(
        data, [n for n, _ in ids], proto["bootstrap_reps"], proto["seeds"]["bootstrap_test"]
    )
    if comparisons:
        pd.DataFrame(comparisons).to_csv(folder / "comparison.csv", index=False)
        pairs = []
        for i, (n, m) in enumerate(ids):
            for j, seed in enumerate(seeds):
                a, b = data[i, :, j]
                pairs.append(
                    dict(
                        scale=n,
                        instance_id=m,
                        seed=seed,
                        baseline=a,
                        challenger=b,
                        distance_saved=a - b,
                        gain_pct=100 * (a - b) / a if a > 0 else np.nan,
                    )
                )
        pd.DataFrame(pairs).to_csv(folder / "pairs.csv", index=False)
    report = []
    for k in names:
        for n in (10, 25, 50, 100):
            part = [r for r in rows if r["scale"] == n and r["variant"] == k]
            df = pd.DataFrame(
                [
                    dict(
                        instance=r["instance_id"],
                        distance=r["objective_int"],
                        vehicles=r["num_vehicles"],
                        elapsed=r["solve_time_sec"],
                        attempts=r["metadata"]["attempts"],
                        first=r["metadata"]["first_feasible_sec"],
                        feasible=float(r["status"] == "FEASIBLE"),
                        gap=100 * (r["objective_int"] / opt[r["instance_id"]] - 1)
                        if opt.get(r["instance_id"]) and r["objective_int"] is not None
                        else None,
                    )
                    for r in part
                ]
            )
            numeric = df.set_index("instance").astype(float)
            groups = numeric.groupby(level=0).mean()
            cv = numeric.groupby(level=0).distance.std() / groups.distance
            report.append(
                dict(
                    variant=k,
                    scale=n,
                    **groups.mean().to_dict(),
                    cv_pct=cv.mean() * 100,
                    gap_maps=groups.gap.count(),
                    distance_maps=groups.distance.count(),
                )
            )
    frame = pd.DataFrame(report)
    fig, axes = plt.subplots(1, 3, figsize=(6.28, 2.45))
    fig.subplots_adjust(left=0.09, right=0.99, bottom=0.32, top=0.89, wspace=0.58)
    labels = ["Fixed pheromone", "Updated pheromone"] if ablation else ["Baseline", "Selected ACO"]
    for col, key in enumerate(("distance", "feasible", "first")):
        ax = axes[col]
        panel(ax, "abc"[col])
        for i, k in enumerate(names):
            sub = frame[frame.variant == k]
            ax.plot(
                sub.scale.astype(str),
                sub[key] * (100 if key == "feasible" else 1),
                marker="so"[i],
                label=labels[i],
                mfc="white",
                color=GRAY
                if not i
                else COLORS[cfg["solvers"][-1]["params"].get("strategy", "ib_aco")],
                ls="--" if not i else "-",
            )
        ax.set(
            xlabel="Customers",
            ylabel=("Mean distance", "Feasible runs (%)", "Time to first solution (s)")[col],
        )
        if col == 1:
            ax.set_ylim(-3, 103)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=2)
    export(folder, "08_pheromone" if ablation else "07_generalization", fig, frame)
    provenance(folder, paths, command)
