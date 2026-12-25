"""离线批次独立复核模块（仅调用 core.validator 与 core.data_loader，不依赖任何 solver）。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class BatchAuditSummary:
    """批次离线复核统计摘要（严格区分限时无解/已证不可行与提交非法路线/错误目标值）。"""

    batch_dir: Path
    total_runs: int
    feasible_runs: int
    unsolved_or_infeasible_runs: int
    invalid_runs: int
    trace_points_checked: int
    invalid_trace_points: int

    @property
    def passed(self) -> bool:
        """当且仅当不存在非法路线/目标不符的运行记录或轨迹点时通过审计。"""
        return self.total_runs > 0 and self.invalid_runs == 0 and self.invalid_trace_points == 0


def validate_batch_dir(batch_dir: str | Path) -> BatchAuditSummary:
    """读取批次目录的 run_meta.json、runs.jsonl（含阶段快照）与 traces.jsonl，独立逐条复核路线。"""
    import json
    from typing import Any

    from vrptw.core.data_loader import load_processed_instance, sha256
    from vrptw.core.schema import Instance
    from vrptw.core.validator import validate_routes

    path = Path(batch_dir)
    meta = json.loads((path / "run_meta.json").read_text(encoding="utf-8"))
    instances = {}
    for src in meta["inputs"]:
        p = Path(src["path"].replace("\\", "/"))
        if sha256(p) != src["sha256"]:
            raise ValueError(f"Input hash mismatch {p}")
        inst = load_processed_instance(p)
        instances[inst.instance_id, inst.scale] = inst

    def valid(instance: Instance, item: dict[str, Any]) -> bool:
        report = validate_routes(instance, item["routes"], item["objective_int"])
        return bool(
            report.is_feasible
            and report.objective_matches_reported
            and item["num_vehicles"] == report.num_vehicles
            and item["total_distance"] == report.recomputed_distance
        )

    runs = {}
    good = invalid = unsolved = traces = bad = 0
    for line in (path / "runs.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        inst = instances[r["instance_id"], r["scale"]]
        if r["run_id"] in runs:
            raise ValueError("Duplicate run ID")
        runs[r["run_id"]] = inst
        if not all(valid(inst, s) for s in r["stage_snapshots"].values()):
            invalid += 1
        elif (
            r["status"] in ("UNKNOWN", "INFEASIBLE")
            and r["routes"] is None
            and r["objective_int"] is None
        ):
            unsolved += 1
        elif r["status"] in ("OPTIMAL", "FEASIBLE") and valid(inst, r):
            good += 1
        else:
            invalid += 1
    last: dict[str, float] = {}
    for line in (path / "traces.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        traces += 1
        key = r["run_id"]
        if key not in runs or r["elapsed_sec"] < last.get(key, 0) or not valid(runs[key], r):
            bad += 1
        last[key] = r["elapsed_sec"]
    return BatchAuditSummary(path, len(runs), good, unsolved, invalid, traces, bad)
