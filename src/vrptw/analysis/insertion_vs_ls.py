"""从主实验 runs.jsonl 直接提取纯插入 vs 插入+局部搜索对照结果。"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean, median
from typing import Any


def extract_insertion_vs_ls(
    batch_dir: str | Path,
    output_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """每条启发式运行记录生成一行，保留无效配对并仅对有效配对计算差值。"""
    rows = []
    with (Path(batch_dir) / "runs.jsonl").open(encoding="utf-8") as log:
        for line in log:
            run = json.loads(line)
            if run["algorithm"] != "heuristic":
                continue
            initial = run.get("stage_snapshots", {}).get("initial", {})
            init_time = initial.get("elapsed_sec")
            final_time = run["solve_time_sec"]
            init_distance = initial.get("total_distance")
            final_distance = run.get("total_distance")
            paired = (
                initial.get("validation", {}).get("is_feasible") is True
                and run.get("validation", {}).get("is_feasible") is True
                and init_distance is not None
                and final_distance is not None
                and init_time is not None
                and 0 <= init_time <= final_time
            )
            reduction = init_distance - final_distance if paired else None
            rows.append(
                dict(
                    run_id=run["run_id"],
                    scale=run["scale"],
                    instance_id=run["instance_id"],
                    variant=run["variant"],
                    seed=run["seed"],
                    repeat_idx=run["repeat_idx"],
                    status=run["status"],
                    stop_reason=run["stop_reason"],
                    valid_pair=paired,
                    init_objective_int=initial.get("objective_int"),
                    final_objective_int=run.get("objective_int"),
                    init_distance=init_distance,
                    final_distance=final_distance,
                    distance_reduction=reduction,
                    distance_reduction_pct=100 * reduction / init_distance
                    if reduction is not None and init_distance
                    else None,
                    init_vehicles=initial.get("num_vehicles"),
                    final_vehicles=run.get("num_vehicles"),
                    init_time_sec=init_time,
                    final_time_sec=final_time,
                    additional_time_sec=final_time - init_time if paired else None,
                    iterations=run.get("iterations"),
                )
            )
    if not rows:
        raise ValueError("No heuristic runs in batch")
    if output_path is not None:
        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        fields = list(rows[0])
        with output.open("w", encoding="utf-8", newline="") as report:
            if output.suffix.lower() == ".md":
                report.write("| " + " | ".join(fields) + " |\n")
                report.write("| " + " | ".join(["---"] * len(fields)) + " |\n")
                for row in rows:
                    values = ["" if row[key] is None else str(row[key]) for key in fields]
                    report.write("| " + " | ".join(v.replace("|", r"\|") for v in values) + " |\n")
            else:
                writer = csv.DictWriter(report, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)
    return rows


def summarize_pairs(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[row["scale"], row["variant"]].append(row)
    summaries = []
    for (scale, variant), group in sorted(groups.items()):
        pairs = [row for row in group if row["valid_pair"]]
        reductions = [
            row["distance_reduction_pct"]
            for row in pairs
            if row["distance_reduction_pct"] is not None
        ]
        summary = dict(
            scale=scale,
            variant=variant,
            runs=len(group),
            valid_pairs=len(pairs),
            improved=sum(row["distance_reduction"] > 0 for row in pairs),
            tied=sum(row["distance_reduction"] == 0 for row in pairs),
            worsened=sum(row["distance_reduction"] < 0 for row in pairs),
            timeouts=sum(row["stop_reason"] == "TIME_LIMIT" for row in group),
            mean_reduction_pct=mean(reductions) if reductions else None,
        )
        for stage in ("init", "final"):
            for measure in ("distance", "vehicles"):
                field = f"{stage}_{measure}"
                summary[f"mean_{field}"] = mean(row[field] for row in pairs) if pairs else None
            summary[f"median_{stage}_ms"] = (
                1000 * median(row[f"{stage}_time_sec"] for row in pairs) if pairs else None
            )
        summaries.append(summary)
    return summaries


def plot_summary(
    rows: list[dict[str, Any]],
    summary: list[dict[str, Any]],
    output: Path,
    split: str | None = None,
) -> None:
    from matplotlib import pyplot as plt

    variants = sorted({row["variant"] for row in summary})
    figure, axes = plt.subplots(
        len(variants), 2, figsize=(9, 4 * len(variants)), layout="constrained", squeeze=False
    )
    for variant, (distance, timing) in zip(variants, axes, strict=True):
        group = [row for row in summary if row["variant"] == variant]
        sizes = [row["scale"] for row in group]
        distance.boxplot(
            [
                [
                    row["distance_reduction_pct"]
                    for row in rows
                    if row["variant"] == variant
                    and row["scale"] == size
                    and row["distance_reduction_pct"] is not None
                ]
                for size in sizes
            ],
            patch_artist=True,
            boxprops={"facecolor": "#a2d0d3"},
            medianprops={"color": "#153248"},
        )
        distance.set_xticks(range(1, len(sizes) + 1), sizes)
        distance.set(title=variant, xlabel="Customers", ylabel="Distance reduction (%)")
        distance.axhline(0, linewidth=0.8, color="#758390", linestyle="--")
        for stage, label, color in (
            ("init", "Insertion", "#287b86"),
            ("final", "Insertion + local search", "#bd5526"),
        ):
            times = [row[f"median_{stage}_ms"] for row in group]
            timing.plot(range(len(sizes)), times, "o-", color=color, label=label)
        timing.set_xticks(range(len(sizes)), sizes)
        timing.set(
            title=variant, xlabel="Customers", ylabel="Median cumulative time (ms)", yscale="log"
        )
        timing.legend(frameon=False)
        for axis in (distance, timing):
            axis.grid(axis="y", alpha=0.2)
            axis.spines[["top", "right"]].set_visible(False)
    partition = f" · {split} partition" if split else ""
    figure.suptitle(f"Insertion and local search{partition}")
    figure.savefig(output, dpi=220)
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    output = args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    rows = extract_insertion_vs_ls(args.batch_dir, output / "insertion_vs_ls.csv")
    summary = summarize_pairs(rows)
    with (output / "scale_summary.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)
    meta_path = args.batch_dir / "run_meta.json"
    split = None
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        split = meta.get("config", {}).get("split")
    plot_summary(rows, summary, output / "insertion_vs_ls.png", split)
    print(f"Summarized {len(rows)} heuristic runs in {output}")


if __name__ == "__main__":
    main()
