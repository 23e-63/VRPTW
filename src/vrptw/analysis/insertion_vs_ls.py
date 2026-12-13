"""从主实验 runs.jsonl 直接提取纯插入 vs 插入+局部搜索对照结果。"""

from __future__ import annotations

import csv
import json
from pathlib import Path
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
