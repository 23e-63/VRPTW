"""ACO event semantics, shared by batch auditing and report generation."""

import math
from collections import defaultdict
from typing import Any

Row = dict[str, Any]


def _time(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def validate_traces(rows: list[Row], points: list[Row], ants: dict[str, int]) -> None:
    by_run: dict[str, list[Row]] = defaultdict(list)
    for pt in points:
        by_run[pt["run_id"]].append(pt)
    seen = set()
    for row in rows:
        uid = row["run_id"]
        trace = by_run.pop(uid, [])
        md = row["metadata"]
        elapsed, budget = row["solve_time_sec"], row["budget_sec"]
        # Historical batches recorded only the runner's elapsed time.
        decision = md.get("stop_decision_sec", elapsed)
        rounds, count = row["iterations"], md["attempts"]
        failures, interrupted = md["failures"], md["interrupted"]
        size = ants[row["variant"]]
        timed = row["stop_reason"] == "TIME_LIMIT"
        if (
            uid in seen
            or not _time(elapsed)
            or not _time(budget)
            or not elapsed
            or not budget
            or row["stop_reason"] not in ("TIME_LIMIT", "ITER_LIMIT")
            or not _time(decision)
            or decision > elapsed
            or timed != (decision >= budget)
            or any(type(x) is not int or x < 0 for x in (count, rounds, failures, interrupted))
            or interrupted > 1
            or failures + interrupted > count
            or not interrupted <= count - rounds * size <= (size if timed else 0)
        ):
            raise ValueError(f"Invalid ACO timing or attempts: {uid}")
        seen.add(uid)
        first, best = md["first_feasible_sec"], md["best_sec"]
        if row["status"] == "UNKNOWN":
            if (
                count != failures + interrupted
                or trace
                or any(x is not None for x in (first, best, row["objective_int"], row["routes"]))
            ):
                raise ValueError(f"Trace for unsolved run: {uid}")
            continue
        if (
            row["status"] != "FEASIBLE"
            or not trace
            or not _time(first)
            or not _time(best)
            or trace[0]["elapsed_sec"] != first
            or trace[-1]["elapsed_sec"] != best
            or trace[-1]["objective_int"] != row["objective_int"]
            or len(trace) > count - failures - interrupted
        ):
            raise ValueError(f"Invalid trace endpoints: {uid}")
        # An unfinished last round can yield a valid improvement before the deadline.
        previous_time, previous_round, previous_cost = 0.0, 0, math.inf
        in_round = 0
        for index, pt in enumerate(trace):
            sec, n, cost = pt["elapsed_sec"], pt["iteration"], pt["objective_int"]
            in_round = in_round + 1 if n == previous_round else 1
            if (
                pt["event"] != ("improvement" if index else "first_feasible")
                or not _time(sec)
                or not previous_time <= sec <= decision
                or sec >= budget
                or type(n) is not int
                or n < max(1, previous_round)
                or (index == 0 and (n - 1) * size > failures)
                or in_round > size
                or (n - 1) * size + in_round > count - interrupted
                or type(cost) is not int
                or not 0 <= cost < previous_cost
            ):
                raise ValueError(f"Invalid ACO event {index}: {uid}")
            previous_time, previous_round, previous_cost = sec, n, cost
    if by_run:
        raise ValueError(f"Orphan trace: {next(iter(by_run))}")
