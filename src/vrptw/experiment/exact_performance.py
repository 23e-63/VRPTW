"""Repeated exact-solver timings and a separate small-prefix DP comparison."""

import csv
import json
import math
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from statistics import mean, median, stdev
from time import perf_counter
from typing import Any

from vrptw.core.data_loader import load_processed_instance, sha256
from vrptw.core.schema import Instance, SolveStatus
from vrptw.core.validator import validate_routes
from vrptw.solvers.exact.optimized_dp import OptimizedDPSolver, partition, small_pool

from .audit import validate_batch_dir

Row = dict[str, Any]
REPEATS = 5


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
    """Reject incomplete pairs or proofs before computing any timing statistics."""
    audit = validate_batch_dir(batch)
    if not audit.passed or audit.feasible_runs != audit.total_runs:
        raise ValueError(f"Failed route audit: {audit}")
    with Path("data/reference/c1_exact_objectives.csv").open() as f:
        ref = {
            (int(r["scale"]), r["instance_id"]): int(r["objective_int"]) for r in csv.DictReader(f)
        }
    paired: dict[tuple[int, str, int], Row] = defaultdict(dict)
    for line in (batch / "runs.jsonl").read_text().splitlines():
        r = json.loads(line)
        k = (r["scale"], r["instance_id"])
        pair = paired[*k, r["repeat_idx"]]
        alg = r["algorithm"]
        if (
            alg in pair
            or r["seed"] != 42
            or r["status"] != "OPTIMAL"
            or r["stop_reason"] != "PROVEN_OPTIMAL"
            or not r["objective_int"] == r["best_bound_int"] == ref[k]
        ):
            raise ValueError(f"Unexpected result: {r['run_id']}")
        pair[alg] = r
    if len(ref) != 36 or {(n, name) for n, name, _ in paired} != ref.keys():
        raise ValueError("Expected the complete 36-instance C1 benchmark")
    rows = []
    for (n, name, idx), pair in sorted(paired.items()):
        if pair.keys() != {"exact_dp", "exact_cpsat"}:
            raise ValueError(f"Incomplete pair: {n}/{name}/{idx}")
        dp, cp = pair["exact_dp"], pair["exact_cpsat"]
        m = dp["metadata"]
        rows.append(
            dict(
                scale=n,
                instance_id=name,
                repeat_idx=idx,
                objective_int=dp["objective_int"],
                dp_s=dp["solve_time_sec"],
                cpsat_s=cp["solve_time_sec"],
                seed_cost=m.get("seed_cost"),
                seed_columns=m.get("seed_columns"),
                pricing_rounds=m.get("pricing_rounds"),
                lower_milli=m.get("lower_milli"),
                final_columns=m["eligible"],
                final_partition_states=m["partition_states"],
            )
        )
    instances, scales = _summaries(rows, "cpsat")
    _write(batch / "paired_timings.csv", rows)
    _write(batch / "instance_summary.csv", instances)
    _write(batch / "scale_summary.csv", scales)


def _timed_dp(inst: Instance, optimized: bool) -> Row:
    budget = 30.0
    solver = OptimizedDPSolver()
    start = perf_counter()
    if optimized:
        result = solver.solve(inst, budget, 42, {"max_iterations": 150}, start_time=start)
        elapsed = perf_counter() - start
        if result.status != SolveStatus.OPTIMAL or result.best_bound_int != result.objective_int:
            raise ValueError("Prefix DP failed to prove optimality")
        cost, routes = result.objective_int, result.routes
        columns, states = result.metadata["eligible"], result.metadata["partition_states"]
    else:
        # Same exhaustive kernels as n<=10, only on the bounded diagnostic prefixes.
        pool = small_pool(inst, start + budget)
        cost, routes, states = partition(
            pool, inst.num_customers, inst.max_vehicles, start + budget
        )
        elapsed = perf_counter() - start
        columns = len(pool)
    check = validate_routes(inst, routes, cost)
    if not check.is_feasible or not check.objective_matches_reported:
        raise ValueError(check.violations)
    return dict(objective_int=cost, seconds=elapsed, columns=columns, states=states, routes=routes)


def compare_prefixes(batch: Path) -> None:
    """Time both implementations on identical n=11..13 prefixes, never in the main grid."""
    meta = json.loads((batch / "run_meta.json").read_text())
    inputs = [p for p in meta["inputs"] if Path(p["path"]).parent.name == "n25"]
    if len(inputs) != 9:
        raise ValueError("Expected nine n=25 sources")
    rows = []
    for i, src in enumerate(inputs):
        path = Path(src["path"])
        if sha256(path) != src["sha256"]:
            raise ValueError(f"Changed prefix source: {path}")
        source = load_processed_instance(path)
        for n in (11, 12, 13):
            matrix = tuple(row[: n + 1] for row in source.distance_matrix_int[: n + 1])
            inst = replace(source, scale=n, nodes=source.nodes[: n + 1], distance_matrix_int=matrix)
            OptimizedDPSolver().prepare(inst)  # exclude imports and compilation
            for idx in range(REPEATS):
                first = (i + idx + n) % 2 == 0
                results = {opt: _timed_dp(inst, opt) for opt in (first, not first)}
                a, b = results[True], results[False]
                if a["objective_int"] != b["objective_int"]:
                    raise ValueError(f"Prefix mismatch: {source.instance_id}/{n}")
                rows.append(
                    dict(
                        scale=n,
                        instance_id=source.instance_id,
                        repeat_idx=idx,
                        objective_int=a["objective_int"],
                        dp_first=first,
                        dp_s=a["seconds"],
                        baseline_s=b["seconds"],
                        dp_final_columns=a["columns"],
                        baseline_columns=b["columns"],
                        dp_final_states=a["states"],
                        baseline_states=b["states"],
                        dp_routes=json.dumps(a["routes"]),
                        baseline_routes=json.dumps(b["routes"]),
                    )
                )
    instances, scales = _summaries(rows, "baseline")
    _write(batch / "prefix_timings.csv", rows)
    _write(batch / "prefix_instances.csv", instances)
    _write(batch / "prefix_summary.csv", scales)


def check_short_budget(batch: Path) -> None:
    """Separate 10 ms stress pass; do not pool timeout data with proof timings."""
    from .runner import execute

    meta = json.loads((batch / "run_meta.json").read_text())
    targets = {
        (r["scale"], r["instance_id"]): r["objective_int"]
        for r in map(json.loads, (batch / "runs.jsonl").read_text().splitlines())
    }
    rows = []
    budget = 0.01
    for source in meta["inputs"]:
        inst = load_processed_instance(source["path"])
        optimum = targets[inst.scale, inst.instance_id]
        for entry in meta["config"]["solvers"]:
            result, _ = execute(inst, entry, 42, budget)
            status, cost = result["status"], result["objective_int"]
            bound = result["best_bound_int"]
            feasible = status in (SolveStatus.OPTIMAL, SolveStatus.FEASIBLE)
            check = result["validation"]
            if (
                status == SolveStatus.INFEASIBLE
                or (bound is not None and bound > optimum)
                or (status == SolveStatus.OPTIMAL and not cost == bound == optimum)
                or (
                    feasible
                    and (
                        not check["is_feasible"]
                        or not check["objective_matches_reported"]
                        or cost < optimum
                    )
                )
                or (not feasible and (cost is not None or result["routes"] is not None))
            ):
                raise ValueError(f"Inconsistent limited result: {inst.instance_id}/{inst.scale}")
            rows.append(
                dict(
                    scale=inst.scale,
                    instance_id=inst.instance_id,
                    algorithm=entry["algorithm"],
                    budget_s=budget,
                    elapsed_s=result["solve_time_sec"],
                    status=status,
                    stop_reason=result["stop_reason"],
                    objective_int=cost,
                    bound=bound,
                    optimum=optimum,
                    routes=json.dumps(result["routes"]),
                )
            )
    _write(batch / "short_budget.csv", rows)
