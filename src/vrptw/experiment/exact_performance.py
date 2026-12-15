"""Timing dispersion for repetitions, and split-level performance of independent runs."""

import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean, median, stdev
from typing import Any

from .audit import validate_batch_dir

Row = dict[str, Any]
REPEATS = 5  # diagnostic repetitions only


def _write(path: Path, rows: list[Row]) -> None:
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _stats(times: list[float], prefix: str) -> Row:
    if not all(math.isfinite(t) and t > 0 for t in times):
        raise ValueError("Invalid solve time")
    return {f"{prefix}_{op.__name__}_s": op(times) for op in (mean, median, stdev, min, max)}


def _summaries(rows: list[Row], other: str) -> tuple[list[Row], list[Row]]:
    """Distinguish pooled timing dispersion from variability within an instance."""
    groups: dict[tuple[int, str], list[Row]] = defaultdict(list)
    for row in rows:
        groups[row["scale"], row["instance_id"]].append(row)
    per_instance, per_scale = [], []
    for (n, name), group in sorted(groups.items()):
        if sorted(r["repeat_idx"] for r in group) != list(range(REPEATS)):
            raise ValueError(f"Missing or duplicate repetition: {n}/{name}")
        if len({r["objective_int"] for r in group}) != 1:
            raise ValueError(f"Inconsistent objectives: {n}/{name}")
        a = [r["dp_s"] for r in group]
        b = [r[f"{other}_s"] for r in group]
        per_instance.append(
            dict(
                scale=n,
                instance_id=name,
                objective_int=group[0]["objective_int"],
                pairs=len(group),
                **_stats(a, "dp"),
                **_stats(b, other),
                mean_ratio=mean(b) / mean(a),
                median_ratio=median(b) / median(a),
            )
        )
    for n in sorted({r["scale"] for r in rows}):
        subset = [r for r in rows if r["scale"] == n]
        a = [r["dp_s"] for r in subset]
        b = [r[f"{other}_s"] for r in subset]
        ratios = [r["median_ratio"] for r in per_instance if r["scale"] == n]
        per_scale.append(
            dict(
                scale=n,
                instances=len(ratios),
                pairs=len(subset),
                **_stats(a, "dp"),
                **_stats(b, other),
                mean_ratio=mean(b) / mean(a),
                median_instance_ratio=median(ratios),
                dp_faster_instances=sum(r > 1 for r in ratios),
            )
        )
    return per_instance, per_scale


def summarize_performance(batch: Path) -> None:
    """Keep timeouts and unknown runs. Never pool standard and random samples."""
    audit = validate_batch_dir(batch)
    if not audit.passed:
        raise ValueError(f"Failed route audit: {audit}")
    rows = list(map(json.loads, (batch / "runs.jsonl").read_text().splitlines()))
    groups: dict[tuple[str, int, str], list[Row]] = defaultdict(list)
    meta = json.loads((batch / "run_meta.json").read_text())
    for r in rows:
        groups[r.get("split", meta["config"]["split"]), r["scale"], r["algorithm"]].append(r)
    out = []
    for (split, n, alg), runs in sorted(groups.items()):
        times = [r["solve_time_sec"] for r in runs]
        if any(t <= 0 or not math.isfinite(t) for t in times):
            raise ValueError("Invalid solve time")
        out.append(
            dict(
                split=split,
                scale=n,
                algorithm=alg,
                observations=len(runs),
                solved=sum(r["objective_int"] is not None for r in runs),
                proven=sum(r["status"] == "OPTIMAL" for r in runs),
                mean_s=mean(times),
                median_s=median(times),
                max_s=max(times),
            )
        )
    _write(batch / "scale_summary.csv", out)
