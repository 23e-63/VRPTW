"""Map-weighted summaries, paired contrasts and monochrome ACO figures."""

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from scripts.aco_batches import SCALES, aco, atomic_json
from vrptw.analysis.aco_plots import STYLE, export, panel
from vrptw.analysis.aco_statistics import compare
from vrptw.experiment.aco_trace import validate_traces

LABEL = {"ib": "IB-ACO", "mmas": "MMAS", "fixed": "Fixed"}
LINES = {
    "ib": ("s", "--", "#525252"),
    "mmas": ("o", "-", "#111111"),
    "fixed": ("^", ":", "#828282"),
}


def records(paths, optima, ablation):
    table = []
    histories = {}
    for m, batch in paths.items():
        rows = aco.lines(batch / "runs.jsonl")
        points = aco.lines(batch / "traces.jsonl")
        validate_traces(rows, points, {r["variant"]: 10 for r in rows})
        if ablation:
            for pt in points:
                histories.setdefault(pt["run_id"], {})[pt["iteration"]] = pt["objective_int"]
        for row in rows:
            md = row["metadata"]
            val = row["validation"]
            d = row["objective_int"]
            opt = optima.get(m)
            table.append(
                dict(
                    batch_id=batch.name,
                    **{
                        key: row[key]
                        for key in (
                            "instance_id",
                            "scale",
                            "variant",
                            "seed",
                            "run_id",
                            "repeat_idx",
                            "status",
                            "stop_reason",
                            "budget_sec",
                            "solve_time_sec",
                            "iterations",
                            "num_vehicles",
                            "objective_int",
                            "total_distance",
                        )
                    },
                    feasible=int(d is not None),
                    optimal=opt,
                    gap_pct=100 * (d / opt - 1) if d is not None and opt else None,
                    failure_pct=100 * md["failures"] / md["attempts"] if md["attempts"] else None,
                    truncated=ablation and row["stop_reason"] == "TIME_LIMIT",
                    routes=json.dumps(row["routes"]),
                    verified=val["is_feasible"],
                    **md,
                )
            )
    df = pd.DataFrame(table).sort_values(["scale", "instance_id", "variant", "seed"])
    for col in [
        "objective_int",
        "total_distance",
        "num_vehicles",
        "first_feasible_sec",
        "best_sec",
        "gap_pct",
        "failure_pct",
    ]:
        df[col] = df[col].astype(float)
    return df, histories


def summarize(df):
    cols = [
        "total_distance",
        "feasible",
        "num_vehicles",
        "gap_pct",
        "first_feasible_sec",
        "best_sec",
        "solve_time_sec",
        "attempts",
        "failure_pct",
        "truncated",
    ]
    maps = df.groupby(["variant", "scale", "instance_id"])
    per_map = maps[cols].mean()
    per_map["cv_pct"] = 100 * maps.total_distance.std() / per_map.total_distance
    groups = per_map.groupby(["variant", "scale"])
    summary = groups.mean()
    for key in ("total_distance", "gap_pct", "cv_pct"):
        summary[key + "_maps"] = groups[key].count()
    summary["runs"] = df.groupby(["variant", "scale"]).size()
    return per_map.reset_index(), summary.reset_index()


def contrasts(df, rows, kind, plan, folder):
    names = list(plan["groups"][kind])
    spec = plan["config"]
    seeds = spec[kind]["seeds"]
    ids = sorted(plan["maps"], key=lambda m: (plan["maps"][m]["scale"], m))
    sizes = [plan["maps"][m]["scale"] for m in ids]
    data = aco.cube(rows, ids, names, seeds)
    keys = ["scale", "instance_id", "seed"]
    full = df.groupby(keys).truncated.sum() == 0
    index = df.set_index(keys + ["variant"])
    base = names[0]
    summaries = []
    for i, other in enumerate(names[1:], 1):
        table = pd.DataFrame(
            compare(
                data[:, [0, i], :], sizes, reps=spec["bootstrap_reps"], seed=spec["bootstrap_seed"]
            )
        )
        table.insert(0, "baseline", base)
        table.insert(1, "challenger", other)
        if kind == "ablation":
            table.to_csv(folder / f"{other}_vs_fixed.csv", index=False)
        summaries.append(table)
    combined = pd.concat(summaries, ignore_index=True)
    combined.to_csv(folder / "comparison.csv", index=False)
    pairs = index.total_distance.unstack("variant")
    pairs["all_arms_complete"] = full
    for name in names:
        pairs[name + "_run_id"] = index.run_id.xs(name, level="variant")
    for name in names[1:]:
        pairs[name + "_gain_pct"] = 100 * (pairs[base] - pairs[name]) / pairs[base]
        a, b = pairs[base].fillna(np.inf), pairs[name].fillna(np.inf)
        pairs[name + "_score"] = (b < a).astype(float) + 0.5 * (b == a)
    pairs.to_csv(folder / "pairs.csv")
    if kind == "ablation":
        valid = pairs.loc[full]
        metrics = [n + suffix for n in names[1:] for suffix in ("_gain_pct", "_score")]
        means = valid.groupby(["scale", "instance_id"])[metrics].mean()
        sensitivity = means.groupby("scale").mean().reindex(SCALES)
        sensitivity["complete_pairs"] = valid.groupby("scale").size().reindex(SCALES, fill_value=0)
        sensitivity["maps"] = means.groupby("scale").size().reindex(SCALES, fill_value=0)
        sensitivity.to_csv(folder / "full_budget_sensitivity.csv")
    return combined


def line_panel(ax, x, y, name, offset):
    marker, ls, color = LINES[name]
    ax.plot(x + offset, y, marker=marker, ls=ls, c=color, label=LABEL[name], mfc="white", mew=1)
    ax.set_xticks(x, [str(n) for n in SCALES])
    ax.set_xlabel("Customers")


def scaled_figure(folder, title, summary, names, metrics):
    fig, axes = plt.subplots(1, len(metrics), figsize=(6.3, 2.55))
    x = np.arange(len(SCALES))
    for j, (key, label, mult) in enumerate(metrics):
        ax = axes[j]
        panel(ax, chr(97 + j))
        for i, name in enumerate(names):
            sub = summary[summary.variant == name].sort_values("scale")
            offset = (i - (len(names) - 1) / 2) * 0.095
            line_panel(ax, x, mult * sub[key].to_numpy(), name, offset)
        ax.set_ylabel(label)
        if key == "feasible":
            ax.set_ylim(-3, 104)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=len(names))
    fig.tight_layout(rect=(0, 0.10, 1, 1))
    export(folder, title, fig, summary)


def validation_plots(folder, summary, per_map, comparison):
    scaled_figure(
        folder,
        "07_generalization",
        summary,
        ["ib", "mmas"],
        [
            ("total_distance", "Mean distance", 1),
            ("feasible", "Feasible runs (%)", 100),
            ("first_feasible_sec", "First solution (s)", 1),
        ],
    )
    fig, ax = plt.subplots(figsize=(3.15, 2.25), layout="constrained")
    ax.axvline(0, color="0.55", linestyle="--", lw=0.8)
    for j, row in enumerate(comparison.itertuples()):
        ax.hlines(j, row.gain_pct_low, row.gain_pct_high, color="0.25", lw=1.1)
        ax.plot(row.gain_pct, j, "D" if j == 4 else "o", color="black", ms=4)
    ax.set_yticks(range(5), ["10", "25", "50", "100", "All"])
    ax.set_ylim(4.6, -0.6)
    ax.set(xlabel="MMAS distance reduction (%)   ·   95% CI", ylabel="Customers")
    export(folder, "09_improvement", fig, comparison)
    fig, ax = plt.subplots(figsize=(4.7, 2.55), layout="constrained")
    for i, name in enumerate(("ib", "mmas")):
        sub = per_map[per_map.variant == name]
        pos = np.arange(4) + (i - 0.5) * 0.33
        bp = ax.boxplot(
            [sub[sub.scale == n].gap_pct.dropna() for n in SCALES],
            positions=pos,
            patch_artist=True,
            widths=0.275,
            manage_ticks=False,
            medianprops=dict(color="black"),
            flierprops=dict(marker=".", ms=3, mec="0.3"),
        )
        for box in bp["boxes"]:
            box.set_facecolor(["white", "0.6"][i])
        bp["boxes"][0].set_label(LABEL[name])
    ax.set_xticks(range(4), SCALES)
    ax.set(xlabel="Customers", ylabel="Gap to optimum (%)")
    ax.legend(ncol=2, loc="upper left", bbox_to_anchor=(0, 1.21))
    export(folder, "10_optimality_gap", fig, per_map)


def ablation_plots(folder, summary, names, df, histories):
    scaled_figure(
        folder,
        "08_pheromone",
        summary,
        names,
        [
            ("total_distance", "Mean distance", 1),
            ("gap_pct", "Gap to optimum (%)", 1),
            ("feasible", "Feasible runs (%)", 100),
        ],
    )
    scaled_figure(
        folder,
        "12_cost",
        summary,
        names,
        [
            ("solve_time_sec", "Elapsed time (s)", 1),
            ("failure_pct", "Failed attempts (%)", 1),
            ("attempts", "Construction attempts", 1),
        ],
    )
    fig, axes = plt.subplots(2, 2, figsize=(6.3, 4.2), sharex=True)
    data = []
    for j, (ax, n) in enumerate(zip(axes.flat, SCALES, strict=True)):
        panel(ax, chr(97 + j))
        ax.set_title(f"{n} customers", fontsize=8)
        for name in names:
            sub = df[(df.variant == name) & (df.scale == n)]
            values = np.full((len(sub), 200), np.nan)
            for k, row in enumerate(sub.itertuples()):
                for t, cost in histories.get(row.run_id, {}).items():
                    if t <= row.iterations:
                        values[k, t - 1 : row.iterations] = cost
            matrix = pd.DataFrame(values, index=sub.instance_id)
            means = matrix.groupby(level=0).mean()
            costs = means.mean()
            for idx, cost in enumerate(costs):
                data.append(
                    dict(
                        variant=name,
                        scale=n,
                        iteration=idx + 1,
                        distance=cost,
                        feasible_runs=int(matrix.iloc[:, idx].count()),
                        maps=int(means.iloc[:, idx].count()),
                        completed_runs=int((sub.iterations >= idx + 1).sum()),
                    )
                )
            _, ls, c = LINES[name]
            ax.plot(np.arange(1, 201), costs, ls=ls, c=c, label=LABEL[name])
        if j >= 2:
            ax.set_xlabel("Completed iterations")
        if j % 2 == 0:
            ax.set_ylabel("Mean best distance")
    fig.legend(*axes.flat[0].get_legend_handles_labels(), loc="lower center", ncol=3)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    export(folder, "11_convergence", fig, data)


def render(root, kind, plan, paths, *, command="python -m scripts.run_aco_evaluation --analyze"):
    folder = root / kind / "summary"
    plots = root / kind / "figures"
    for directory in (folder, plots):
        directory.mkdir(parents=True, exist_ok=True)
    rows = [r for path in paths.values() for r in aco.lines(path / "runs.jsonl")]
    df, histories = records(paths, plan["optima"], kind == "ablation")
    df.to_csv(folder / "all_runs.csv", index=False, encoding="utf-8-sig")
    per_map, summary = summarize(df)
    per_map.to_csv(folder / "instance_summary.csv", index=False)
    summary.to_csv(folder / "scale_summary.csv", index=False)
    comparison = contrasts(df, rows, kind, plan, folder)
    with plt.rc_context(STYLE):
        if kind == "validation":
            validation_plots(plots, summary, per_map, comparison)
        else:
            ablation_plots(plots, summary, list(plan["groups"][kind]), df, histories)
    atomic_json(
        plots / "sources.json",
        dict(
            batches={m: p.name for m, p in paths.items()},
            bootstrap_seed=plan["config"]["bootstrap_seed"],
            reps=plan["config"]["bootstrap_reps"],
            script_sha256=aco.sha256(Path(__file__)),
            command=command,
        ),
    )


def report(root, audit):
    """Create a local LaTeX insert only after all 160 receipts have been audited."""

    def number(x, digits=2):
        return f"{x:.{digits}f}" if np.isfinite(x) else "--"

    result = [
        r"\subsection{独立测试与消融结果}",
        r"\begin{center}\small\begin{tabular}{llrrr}\toprule",
        r"实验 & 规模 & 改善率（\%） & 配对胜分 & 胜分的 95\% 置信区间 \\\midrule",
    ]
    for kind in ("validation", "ablation"):
        table = pd.read_csv(root / kind / "summary/comparison.csv")
        for row in table.itertuples():
            scale = "总体" if row.scale == "all" else row.scale
            label = LABEL[row.challenger] + " / " + LABEL[row.baseline]
            result.append(
                f"{label} & {scale} & {number(row.gain_pct)} & "
                f"{row.score:.3f} & [{row.score_low:.3f}, {row.score_high:.3f}] " + r"\\"
            )
        if kind == "validation":
            overall = table[table.scale == "all"].iloc[0]
    result.extend(
        [
            r"\bottomrule\end{tabular}\end{center}",
            "表中前者与后者配对比较，正改善率表示前者的距离更短。"
            f"独立验证中有 {int(overall.pairs)} 对结果双方可行，"
            f"MMAS 的可行率相对 IB 变化 {overall.feasibility_delta * 100:+.2f} 个百分点。",
            "结果支持 MMAS 在独立测试集上的总体改善。"
            if overall.improvement_supported
            else "结果未达到预设的总体改善判定条件。",
            f"消融实验中有 {audit['ablation']['truncated']} 次求解触发时间上限。"
            f"两项实验合计排除 {sum(audit[k]['rejected'] for k in audit)} 个计时异常批次，"
            f"另有 {sum(audit[k]['interrupted'] for k in audit)} 个未完成批次。",
        ]
    )
    tmp = root / "evaluation.partial"
    tmp.write_text("\n".join(result) + "\n", encoding="utf-8")
    tmp.replace(root / "evaluation.tex")
