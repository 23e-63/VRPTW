"""Report audited, locked pairs without filling missing costs or re-running a solver."""

from __future__ import annotations

import argparse
import json
import math
import random
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import fmean, median
from typing import Any

from vrptw.experiment.study import audit
from vrptw.experiment.study_plan import PARTS, PROTOCOL, Row, csv_bytes, verify_plan
from vrptw.experiment.study_review import CHECK, MAIN, require

SCALES = (10, 25, 50, 100)
NAMES = ((MAIN, "routes"), (CHECK, "cp"))


def paired(a: int | None, b: int | None) -> tuple[float, int | None, float | None]:
    """Feasibility first. A tie is worth half a point even for two failures."""
    if a is None or b is None:
        return (0.5 if a == b else float(a is not None)), None, None
    return (0.5 if a == b else float(a < b)), a - b, (a - b) / b if b else None


def excess(cost: int | None, bound: int | None) -> float | None:
    return (cost - bound) / bound if cost is not None and bound else None


def clock_check(run: Row) -> tuple[float, float]:
    """UTC span also includes wrapper overhead, initial compilation and possible suspension."""
    start, end = (datetime.fromisoformat(run[k]) for k in ("started_utc", "finished_utc"))
    duration = (end - start).total_seconds()
    return duration, duration - run["solve_time_sec"]


def case(review: Row, runs: dict[str, Row]) -> Row:
    score, diff, relative = paired(runs[MAIN]["objective_int"], runs[CHECK]["objective_int"])
    optimum = review["upper"] if review["proof"] != "none" else None
    row = {
        k: review[k]
        for k in (
            "split",
            "scale",
            "instance_id",
            "proof",
            "category",
            "comparison",
            "lower",
            "upper",
            "gap",
            "bound_closed",
            "reference",
        )
    }
    row.update(
        optimum=optimum,
        routes_score=score,
        distance_delta=diff,
        relative_delta=relative,
        budget_sec=runs[MAIN]["budget_sec"],
    )
    for alg, label in NAMES:
        run = runs[alg]
        require(run["instance_id"] == review["instance_id"], "Mispaired runs")
        z = run["objective_int"]
        require(review["fixed_arc_costs"].get(alg) == z, "Missing fixed-arc replay")
        row[f"{label}_utc_sec"], row[f"{label}_clock_delta_sec"] = clock_check(run)
        for field in (
            "status",
            "stop_reason",
            "objective_int",
            "best_bound_int",
            "gap",
            "num_vehicles",
            "first_feasible_sec",
            "solve_time_sec",
            "overrun_sec",
        ):
            row[f"{label}_{field}"] = run[field]
        row.update(
            {
                f"{label}_optimal_error": excess(z, optimum),
                f"{label}_error_lower": excess(z, review["upper"]),
                f"{label}_error_upper": excess(z, review["lower"]),
            }
        )
    row.update(
        routes_limit_at=runs[MAIN]["metadata"].get("limit_at"),
        cp_native_status=runs[CHECK]["metadata"]["native_status"],
        cp_clock_alert=abs(row["cp_clock_delta_sec"]) > 1.0,
        proof_replay=review.get("replay", {}).get("kind"),
        legal_orders_checked=review.get("exhaustive", {}).get("routes"),
    )
    return row


def series(rows: list[Row], field: str) -> list[Any]:
    return [x[field] for x in rows if x[field] is not None]


def mean(data: list[Any]) -> float | None:
    return fmean(data) if data else None


def describe(group: str, rows: list[Row]) -> Row:
    counts = Counter(x["proof"] for x in rows)
    scores = Counter(x["routes_score"] for x in rows)
    distances = series(rows, "distance_delta")
    return dict(
        group=group,
        maps=len(rows),
        dual=counts["dual"],
        single=counts["single"],
        routes_only=sum(r["category"] == "left_optimal" for r in rows),
        cp_only=sum(r["category"] == "right_optimal" for r in rows),
        unproved=counts["none"],
        joint_feasible=len(distances),
        joint_failed=sum(r["comparison"] == "no_solution" for r in rows),
        routes_wins=scores[1.0],
        ties=scores[0.5],
        cp_wins=scores[0.0],
        score=mean(series(rows, "routes_score")),
        mean_distance_delta=mean(distances),
        mean_relative_delta=mean(series(rows, "relative_delta")),
        mean_joint_gap=mean(series(rows, "gap")),
        worst_joint_gap=max(series(rows, "gap"), default=None),
        unproved_mean_gap=mean(series([r for r in rows if r["proof"] == "none"], "gap")),
    )


def solver_stats(group: str, rows: list[Row], alg: str, label: str) -> Row:
    def data(field: str) -> list[Any]:
        return series(rows, f"{label}_{field}")

    statuses = Counter(data("status"))
    stopped = Counter(data("stop_reason"))
    times = data("solve_time_sec")
    first = data("first_feasible_sec")
    gaps = data("gap")
    return dict(
        group=group,
        algorithm=alg,
        runs=len(rows),
        feasible=len(first),
        optimal=statuses["OPTIMAL"],
        feasible_unproved=statuses["FEASIBLE"],
        unknown=statuses["UNKNOWN"],
        infeasible=statuses["INFEASIBLE"],
        time_limit=stopped["TIME_LIMIT"],
        resource_limit=stopped["RESOURCE_LIMIT"],
        total_sec=math.fsum(times),
        mean_sec=mean(times),
        median_sec=median(times),
        max_sec=max(times),
        mean_first_sec=mean(first),
        median_first_sec=median(first) if first else None,
        overrun_count=sum(x > 0 for x in data("overrun_sec")),
        max_overrun_sec=max(data("overrun_sec")),
        mean_distance=mean(data("objective_int")),
        mean_vehicles=mean(data("num_vehicles")),
        gaps=len(gaps),
        mean_gap=mean(gaps),
        worst_gap=max(gaps, default=None),
        median_gap=median(gaps) if gaps else None,
    )


def equal_means(strata: list[list[Row]], key: str) -> float | None:
    means = [mean(series(g, key)) for g in strata]
    return None if None in means else fmean(x for x in means if x is not None)


def percentile(ordered: list[float], p: float) -> float:
    target = (len(ordered) - 1) * p
    j = math.floor(target)
    return ordered[j] + (ordered[math.ceil(target)] - ordered[j]) * (target - j)


def bootstrap(strata: list[list[Row]], seed: int, reps: int) -> list[Row]:
    """Use the very same resampled maps for all contrasts, including missing pairs."""
    rng = random.Random(seed)
    keys = ("routes_score", "distance_delta", "relative_delta")
    samples: dict[str, list[float]] = {key: [] for key in keys}
    for _ in range(reps):
        selected = [rng.choices(group, k=len(group)) for group in strata]
        for key in keys:
            value = equal_means(selected, key)
            if value is not None:
                samples[key].append(value)
    out = []
    weights_sq = sum(1 / len(g) for g in strata) / len(strata) ** 2
    width = math.sqrt(math.log(2 / 0.05) * weights_sq / 2)
    for key in keys:
        theta = equal_means(strata, key)
        ordered = sorted(samples[key])
        # Do not discard undefined resamples to make unconditional intervals.
        valid = len(ordered) == reps and theta is not None
        bounded = key == "routes_score" and theta is not None
        out.append(
            dict(
                metric=key,
                estimate=theta,
                seed=seed,
                replicates=reps,
                defined_replicates=len(ordered),
                pct025=percentile(ordered, 0.025) if valid else None,
                pct975=percentile(ordered, 0.975) if valid else None,
                hoeffding_lower=max(0.0, theta - width) if bounded and theta is not None else None,
                hoeffding_upper=min(1.0, theta + width) if bounded and theta is not None else None,
            )
        )
    return out


def read_cases(root: Path) -> list[Row]:
    config, order = verify_plan()
    cases = []
    for split in PARTS:
        folder = root / split
        audit(folder, config, order, split, prove=False)
        runs = [json.loads(s) for s in (folder / "runs.jsonl").read_text().splitlines()]
        reviews = (folder / "reviews.jsonl").read_text().splitlines()
        block = []
        for i, text in enumerate(reviews):
            pair = runs[2 * i : 2 * i + 2]
            block.append(case(json.loads(text), {r["algorithm"]: r for r in pair}))
        cases.extend(sorted(block, key=lambda r: (r["scale"], r["instance_id"])))
    require(len({r["instance_id"] for r in cases}) == len(cases) == 144, "Incomplete study")
    return cases


def clock_sensitivity(strata: list[list[Row]]) -> list[Row]:
    """Post hoc ideal-CP comparison, never used to replace any observed run or status."""
    alerts = [x for layer in strata for x in layer if x["cp_clock_alert"]]
    possible = all(x["optimum"] is not None for x in alerts)
    out = []
    for ideal in (False, True):
        groups = []
        for layer in strata:
            values = []
            for x in layer:
                cp = x["optimum"] if ideal and x["cp_clock_alert"] else x["cp_objective_int"]
                score, diff, rel = paired(x["routes_objective_int"], cp)
                values.append(dict(routes_score=score, distance_delta=diff, relative_delta=rel))
            groups.append(values)
        row: Row = dict(
            scenario="ideal_cp_on_flagged" if ideal else "observed",
            maps=sum(map(len, strata)),
            cp_clock_alerts=len(alerts),
        )
        for key in ("routes_score", "distance_delta", "relative_delta"):
            row[key] = equal_means(groups, key) if possible or not ideal else None
        out.append(row)
    return out


def tables(cases: list[Row], settings: Row) -> dict[str, list[Row]]:
    """Only the held-out maps contribute to the stratified estimates."""
    tune = [r for r in cases if r["split"] == "tune"]
    test = [r for r in cases if r["split"] == "test"]
    standard = [r for r in cases if r["split"] == "standard"]
    require((len(tune), len(test), len(standard)) == (50, 80, 14), "Unexpected split")
    parts = {
        f"test_{n}": sorted([r for r in test if r["scale"] == n], key=lambda r: r["instance_id"])
        for n in SCALES
    }
    require(all(len(group) == 20 for group in parts.values()), "Unbalanced sample")
    strata = list(parts.values())
    groups = {"tune_25": tune, **parts, "test": test}
    paired_rows = [describe(key, rows) for key, rows in groups.items()]
    overall = paired_rows[-1]
    overall.update(
        mean_distance_delta=equal_means(strata, "distance_delta"),
        mean_relative_delta=equal_means(strata, "relative_delta"),
        score=equal_means(strata, "routes_score"),
        mean_joint_gap=equal_means(strata, "gap"),
    )
    return {
        "paired": cases,
        "proofs": paired_rows,
        "sensitivity": clock_sensitivity(strata),
        "solvers": [
            solver_stats(key, rows, alg, label)
            for key, rows in groups.items()
            for alg, label in NAMES
        ],
        "bootstrap": bootstrap(
            strata, settings["seeds"]["bootstrap_test"], settings["bootstrap_reps"]
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("results/published/exact"))
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    base = args.output or args.root
    data = tables(read_cases(args.root), json.loads(PROTOCOL.read_text()))
    if not args.check:
        base.mkdir(parents=True, exist_ok=True)
    for name, rows in data.items():
        file = base / (name + ".csv")
        buf = csv_bytes(rows)
        if args.check or file.exists():
            require(file.read_bytes() == buf, f"Table drift: {file}")
        else:
            with file.open("xb") as stream:
                stream.write(buf)
        print(name, len(rows), "rows", file)


if __name__ == "__main__":
    main()
