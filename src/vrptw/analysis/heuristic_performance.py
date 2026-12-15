"""Summarize and plot the five-repeat paired heuristic experiment."""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean, median, stdev
from typing import Any


def export_performance(batch: Path, reference: Path) -> None:
    with reference.open(encoding="utf-8", newline="") as source:
        optimum = {
            (int(row["scale"]), row["instance_id"]): int(row["objective_int"])
            for row in csv.DictReader(source)
        }
    groups: dict[tuple[int, str], list[dict[str, str]]] = defaultdict(list)
    with (batch / "insertion_vs_ls.csv").open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            groups[int(row["scale"]), row["instance_id"]].append(row)
    if not groups:
        raise ValueError("No paired heuristic runs")

    instances: list[dict[str, Any]] = []
    scales: dict[int, list[dict[str, Any]]] = defaultdict(list)
    timings: dict[int, tuple[list[float], list[float]]] = defaultdict(lambda: ([], []))
    for (scale, name), runs in sorted(groups.items()):
        if (
            sorted(int(row["repeat_idx"]) for row in runs) != list(range(5))
            or len({row["seed"] for row in runs}) != 1
            or any(
                row["valid_pair"] != "True" or row["stop_reason"] != "LOCAL_OPTIMUM" for row in runs
            )
        ):
            raise ValueError(f"Expected five completed valid pairs for {name}, n={scale}")
        for field in (
            "init_objective_int",
            "final_objective_int",
            "init_vehicles",
            "final_vehicles",
        ):
            if len({row[field] for row in runs}) != 1:
                raise ValueError(f"Repeated solutions disagree for {name}, n={scale}: {field}")
        run = runs[0]
        baseline = optimum[scale, name]
        final = int(run["final_objective_int"])
        init_times = [float(row["init_time_sec"]) * 1000 for row in runs]
        final_times = [float(row["final_time_sec"]) * 1000 for row in runs]
        timings[scale][0].extend(init_times)
        timings[scale][1].extend(final_times)
        instance_summary: dict[str, Any] = dict(
            scale=scale,
            instance_id=name,
            repeats=len(runs),
            init_distance=float(run["init_distance"]),
            final_distance=float(run["final_distance"]),
            reduction_pct=float(run["distance_reduction_pct"] or 0),
            optimal_objective_int=baseline,
            final_gap_pct=100 * (final - baseline) / baseline,
            init_vehicles=int(run["init_vehicles"]),
            final_vehicles=int(run["final_vehicles"]),
            init_mean_ms=mean(init_times),
            init_stdev_ms=stdev(init_times),
            final_mean_ms=mean(final_times),
            final_stdev_ms=stdev(final_times),
        )
        instances.append(instance_summary)
        scales[scale].append(instance_summary)

    summaries: list[dict[str, Any]] = []
    for scale, rows in scales.items():
        init_times, final_times = timings[scale]
        summaries.append(
            dict(
                scale=scale,
                instances=len(rows),
                valid_pairs=len(final_times),
                improved_instances=sum(row["reduction_pct"] > 0 for row in rows),
                optimal_matches=sum(row["final_gap_pct"] == 0 for row in rows),
                init_mean_distance=mean(row["init_distance"] for row in rows),
                final_mean_distance=mean(row["final_distance"] for row in rows),
                mean_reduction_pct=mean(row["reduction_pct"] for row in rows),
                mean_final_gap_pct=mean(row["final_gap_pct"] for row in rows),
                init_mean_ms=mean(init_times),
                final_mean_ms=mean(final_times),
                init_median_ms=median(init_times),
                final_median_ms=median(final_times),
            )
        )
    for filename, rows in (("instance_summary.csv", instances), ("scale_summary.csv", summaries)):
        with (batch / filename).open("w", encoding="utf-8", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)

    import matplotlib.pyplot as plt

    sizes = list(scales)
    positions = list(range(len(sizes)))
    figure, (distance, timing) = plt.subplots(1, 2, figsize=(8, 3.15), constrained_layout=True)
    for index, scale in enumerate(sizes):
        reductions = sorted(row["reduction_pct"] for row in scales[scale])
        x = [index + (i - (len(reductions) - 1) / 2) * 0.07 for i in range(len(reductions))]
        distance.scatter(x, reductions, color="#327c88", s=14)
    distance.plot(
        positions,
        [row["mean_reduction_pct"] for row in summaries],
        color="#1c3d61",
        marker="D",
        markersize=4,
        label="Instance mean",
    )
    distance.set_ylabel("Distance reduction (%)")
    timing.plot(
        positions,
        [row["init_median_ms"] for row in summaries],
        color="#327c88",
        marker="o",
        label="Insertion",
    )
    timing.plot(
        positions,
        [row["final_median_ms"] for row in summaries],
        color="#1c3d61",
        marker="s",
        label="Insertion + local search",
    )
    timing.set(yscale="log", ylabel="Median cumulative time (ms)")
    for axis in (distance, timing):
        axis.set_xticks(positions, sizes)
        axis.set_xlabel("Number of customers")
        axis.grid(axis="y", alpha=0.22)
        axis.legend(frameon=False, fontsize=8)
        axis.spines[["top", "right"]].set_visible(False)
    figures = batch / "figures"
    figures.mkdir(exist_ok=True)
    figure.savefig(figures / "insertion_vs_ls.pdf")
    figure.savefig(figures / "insertion_vs_ls.png", dpi=220)
    plt.close(figure)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-dir", type=Path, required=True)
    parser.add_argument(
        "--reference", type=Path, default=Path("data/reference/c1_exact_objectives.csv")
    )
    args = parser.parse_args()
    export_performance(args.batch_dir, args.reference)
