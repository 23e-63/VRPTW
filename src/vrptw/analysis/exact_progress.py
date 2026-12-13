"""Read verified improvement events and a separate 10 ms stress test."""

import csv
import json
import math
from collections import defaultdict
from pathlib import Path

from vrptw.core.data_loader import load_processed_instance
from vrptw.core.validator import validate_routes
from vrptw.experiment.audit import validate_batch_dir

ALGORITHMS = ("exact_dp", "exact_cpsat")


def improvement_series(batch, dp_runs):
    """Index by original run ID, including runs from the independent retest."""
    audit = validate_batch_dir(batch)
    if not audit.passed:
        raise ValueError(f"Invalid routes in {batch}: {audit}")
    series = defaultdict(list)
    with (batch / "traces.jsonl").open() as f:
        for event in map(json.loads, f):
            points = series[event["run_id"]]
            t, z = event["elapsed_sec"], event["objective_int"]
            expected = "improvement" if points else "first_feasible"
            if (
                event["event"] != expected
                or not math.isfinite(t)
                or t < 0
                or (points and (t < points[-1][0] or z >= points[-1][1]))
            ):
                raise ValueError(f"Invalid improvement sequence: {event['run_id']}")
            points.append((t, z))

    curves = {}
    with (batch / "runs.jsonl").open() as f:
        for run in map(json.loads, f):
            key = run["scale"], run["instance_id"], run["repeat_idx"]
            points = series[run["run_id"]]
            if (
                not points
                or points[-1][0] > run["solve_time_sec"]
                or points[-1][1] != dp_runs[key]["objective_int"]
            ):
                raise ValueError(f"Missing or inconsistent trace: {run['run_id']}")
            curves[*key, run["algorithm"]] = points
    return curves


def relative_gap(row, optimum):
    """Return percentage points. Missing objectives never mean zero gap."""
    status = row["status"]
    if int(row["optimum"]) != optimum or optimum <= 0:
        raise ValueError("Short-budget reference mismatch")
    if status == "UNKNOWN" and row["objective_int"] == "" and json.loads(row["routes"]) is None:
        return None
    if status not in {"OPTIMAL", "FEASIBLE"}:
        raise ValueError(f"Inconsistent short-budget status: {status}")
    z = int(row["objective_int"])
    if z < optimum or (status == "OPTIMAL" and z != optimum):
        raise ValueError("Short-budget objective contradicts proven optimum")
    return 100 * (z - optimum) / optimum


def short_budget_gaps(batch, dp_runs):
    inputs = {}
    for item in json.loads((batch / "run_meta.json").read_text())["inputs"]:
        instance = load_processed_instance(Path(item["path"]))
        inputs[instance.scale, instance.instance_id] = instance
    expected = {(n, name, alg) for n, name, _ in dp_runs for alg in ALGORITHMS}
    gaps = {}
    with (batch / "short_budget.csv").open() as f:
        for row in csv.DictReader(f):
            n, name = int(row["scale"]), row["instance_id"]
            key = n, name, row["algorithm"]
            if key not in expected or key in gaps or float(row["budget_s"]) != 0.01:
                raise ValueError(f"Unexpected short-budget sample: {key}")
            gap = relative_gap(row, dp_runs[n, name, 0]["objective_int"])
            if gap is not None:
                report = validate_routes(
                    inputs[n, name], json.loads(row["routes"]), int(row["objective_int"])
                )
                if not (report.is_feasible and report.objective_matches_reported):
                    raise ValueError(f"Invalid short-budget route: {key}")
            gaps[key] = gap, row["status"]
    if gaps.keys() != expected:
        raise ValueError("Incomplete short-budget grid")
    return gaps
