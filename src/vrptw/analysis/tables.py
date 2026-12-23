"""主实验与对照实验结果汇总表生成模块（含可行率、有效配对样本数与最优界 Gap）。"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean, median
from typing import Any

from vrptw.experiment.exact_verification import compare, valid_exact_route_record

EXACT_PEERS = {"exact_dp": "exact_cpsat", "exact_cpsat": "exact_dp"}


def _feasible(run: dict[str, Any]) -> bool:
    return (
        run["status"] in ("OPTIMAL", "FEASIBLE")
        and run.get("validation", {}).get("is_feasible") is True
        and run.get("objective_int") is not None
    )


def summarize_batch_tables(
    batch_dir: str | Path,
    output_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    """按规模、算法和变体汇总，同图、同种子和同重复序号的两端精确结果可配对。"""
    groups: dict[tuple[int, str, str], list[dict[str, Any]]] = defaultdict(list)
    variants: dict[tuple[int, str], set[str]] = defaultdict(set)
    feasible_variants: dict[tuple[int, str, int, int, str], set[str]] = defaultdict(set)
    exact_routes: dict[tuple[int, str, int, int, str], list[dict[str, Any]]] = defaultdict(list)

    def pair_key(run: dict[str, Any]) -> tuple[int, str, int, int]:
        return run["scale"], run["instance_id"], run["seed"], run["repeat_idx"]

    with (Path(batch_dir) / "runs.jsonl").open(encoding="utf-8") as log:
        for line in log:
            run = json.loads(line)
            scale, algorithm, variant = run["scale"], run["algorithm"], run["variant"]
            groups[scale, algorithm, variant].append(run)
            variants[scale, algorithm].add(variant)
            if _feasible(run):
                key = (*pair_key(run), algorithm)
                feasible_variants[key].add(variant)
                if algorithm in EXACT_PEERS and valid_exact_route_record(run):
                    exact_routes[key].append(run)

    rows = []
    for (scale, algorithm, variant), runs in sorted(groups.items()):
        feasible = [run for run in runs if _feasible(run)]
        peer = EXACT_PEERS.get(algorithm)
        paired = proven = 0
        gaps = []
        for run in feasible:
            paired_exact = False
            if peer is not None and valid_exact_route_record(run):
                n, name, seed, idx = pair_key(run)
                peers = exact_routes.get((n, name, seed, idx, peer), [])
                paired_exact = bool(peers)
                for other in peers:
                    dp, cp = (run, other) if algorithm == "exact_dp" else (other, run)
                    if compare(name, n, dp, cp, seed, idx).passed:
                        proven += 1
                        break
            if len(variants[scale, algorithm]) > 1:
                paired += paired_exact or (
                    feasible_variants[(*pair_key(run), algorithm)] == variants[scale, algorithm]
                )
            elif peer is not None and (scale, peer) in variants:
                paired += paired_exact
            else:
                initial = run.get("stage_snapshots", {}).get("initial", {})
                paired += initial.get("validation", {}).get("is_feasible") is True

            bound = run.get("best_bound_int")
            objective = run["objective_int"]
            if bound is not None and bound <= objective:
                gaps.append(100 * (objective - bound) / max(abs(objective), 1))
        times = [run["solve_time_sec"] for run in runs]
        distances = [run["total_distance"] for run in feasible]
        rows.append(
            dict(
                scale=scale,
                algorithm=algorithm,
                variant=variant,
                runs=len(runs),
                feasible_runs=len(feasible),
                paired_runs=paired,
                paired_proven_optimal_runs=proven,
                feasible_rate=len(feasible) / len(runs),
                mean_time_sec=mean(times),
                median_time_sec=median(times),
                mean_distance=mean(distances) if distances else None,
                median_distance=median(distances) if distances else None,
                mean_vehicles=mean(run["num_vehicles"] for run in feasible) if feasible else None,
                bound_gap_runs=len(gaps),
                mean_bound_gap_pct=mean(gaps) if gaps else None,
            )
        )
    if not rows:
        raise ValueError("No runs in batch")
    if output_dir is not None:
        output = Path(output_dir) / "summary.csv"
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("w", encoding="utf-8", newline="") as table:
            writer = csv.DictWriter(table, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    return rows
