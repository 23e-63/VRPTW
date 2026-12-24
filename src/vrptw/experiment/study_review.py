"""Post-solve checks. None of these functions supplies information to a timed solver."""

from __future__ import annotations

import math
from typing import Any

from vrptw.core.route_audit import audit_pair, audit_routes, audit_run
from vrptw.core.schema import Instance
from vrptw.core.validator import validate_routes

Row = dict[str, Any]
MAIN = "exact_dp"
CHECK = "exact_cpsat"


def require(test: object, message: str) -> None:
    if not test:
        raise ValueError(message)


def gap(value: int | None, lower: int | None) -> float | None:
    if value is None or lower is None:
        return None
    if lower > value or lower < 0:
        raise ValueError("Inconsistent study bounds")
    return (value - lower) / value if value else 0.0


def audit_observation(instance: Instance, row: Row, trace: list[Row]) -> None:
    """Verify every incumbent, not just the last one."""
    a = audit_run(instance, row)
    z = a["objective_int"]
    budget = row["budget_sec"]
    require(row["optimal"] == (row["status"] == "OPTIMAL"), "Proof flag mismatch")
    require(row["gap"] == gap(z, row["best_bound_int"]), "Invalid run gap")
    require(row["overrun_sec"] == max(0, row["solve_time_sec"] - budget), "Incorrect overrun")
    require(row["overrun_sec"] == 0 or not row["optimal"], "Out-of-budget proof")
    require(row["threads"] == 1 and not row["repeat_idx"], "Unexpected replication")
    meta = row["metadata"]
    v = validate_routes(instance, row["routes"], z)
    require(v.is_feasible == (z is not None), "Disagreement between validators")
    if z is not None:
        require(v.objective_matches_reported, "Conflicting costs")
    require(
        row["validation"]["is_feasible"] == v.is_feasible
        and row["validation"]["recomputed_objective_int"] == v.recomputed_objective_int,
        "Stale status",
    )
    if row["algorithm"] == CHECK:
        cfg = meta["config"]
        require(
            cfg["num_search_workers"] == 1
            and not cfg["relative_gap_limit"]
            and not cfg["absolute_gap_limit"]
            and cfg["enhanced"],
            "CP configuration drift",
        )
        if row["optimal"]:
            require(
                meta["native_in_time"]
                and meta["native_status"] == "OPTIMAL"
                and meta["bound_source"] == "cp_sat_optimal",
                "Uncertified CP optimality",
            )
        t = meta.get("bound_elapsed_sec")
        require(t is None or 0 <= t <= budget, "Late CP bound")
    else:
        require(row["algorithm"] == MAIN, "Unknown solver")
        history = meta["lower_history"]
        prev = -1
        stamp = 0
        for t, lb, _method in history:
            require(stamp <= t <= budget and prev < lb, "Corrupt progression of bounds")
            stamp, prev = t, lb
        if row["best_bound_int"] is not None:
            require(prev == row["best_bound_int"] and meta["proof_data"], "Missing proof data")

    require(bool(trace) == (z is not None), "Missing or unexpected trace")
    first = trace[0]["elapsed_sec"] if trace else None
    require(
        first == meta["first_feasible_sec"] == row["first_feasible_sec"], "Incorrect first time"
    )
    previous = math.inf
    last = 0.0
    for i, event in enumerate(trace):
        require(event["run_id"] == row["run_id"], "Mixed trace IDs")
        require(event["event"] == ("first_feasible" if i == 0 else "improvement"), "Trace event")
        now = event["elapsed_sec"]
        require(last <= now <= min(row["solve_time_sec"], budget), "Trace outside budget")
        current = event["objective_int"]
        require(current < previous, "Non-improving trace")
        previous, last = current, now
        check = audit_routes(instance, event["routes"], current)
        require(
            event["num_vehicles"] == check["num_vehicles"]
            and event["total_distance"] == current / instance.quantization.scale_factor,
            "Trace field mismatch",
        )
    if trace:
        require(
            previous == z
            and list(map(list, trace[-1]["routes"])) == list(map(list, row["routes"])),
            "Final solution missing from trace",
        )


class _Offline:
    """Allow building all verifier cuts, without a timed solver's incumbent constraint."""

    def __init__(self) -> None:
        self.meta: Row = {"capacity_cuts": 0}

    def check(self, *args: Any, **kwargs: Any) -> None:
        pass

    def record_bound(self, value: int, source: str) -> None:
        pass


def fixed_model_cost(instance: Instance, routes: list[list[int]], seed: int) -> int:
    """Fix every arc, including all zero arcs. There is no further route optimization."""
    from ortools.sat.python import cp_model

    from vrptw.solvers.exact.cp_arc import build_arcs, strengthen, verified_instance

    offline = _Offline()
    x = verified_instance(instance, offline.check)
    model = build_arcs(x, list(range(1, x.num_customers + 1)), x.max_vehicles, offline.check)
    if model is None or not strengthen(x, model, offline):
        raise ValueError("Full mathematical model rejects the instance")
    chosen = {edge for r in routes for edge in zip((0, *r), (*r, 0), strict=True)}
    require(chosen.issubset(model.x), "Audit found a preprocessed-out arc")
    for arc, var in model.x.items():
        model.model.add(var == int(arc in chosen))
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = seed
    solver.parameters.max_time_in_seconds = 10
    solver.parameters.absolute_gap_limit = 0
    solver.parameters.relative_gap_limit = 0
    status = solver.solve(model.model)
    require(status == cp_model.OPTIMAL, "Fixed route replay failed")
    return int(solver.value(model.cost))


def inspect_pair(
    x: Instance, observations: list[Row], reference: int | None = None, *, prove: bool = True
) -> Row:
    by_name = {r["algorithm"]: r for r in observations}
    require(
        len(observations) == 2 and set(by_name) == {MAIN, CHECK}, "Need both independent solvers"
    )
    left, right = by_name[MAIN], by_name[CHECK]
    result = audit_pair(x, left, right, reference=reference)
    if prove and left["best_bound_int"] is not None:
        from vrptw.solvers.exact.certificates import replay_certificate

        result["replay"] = replay_certificate(
            x, left["metadata"]["proof_data"], left["best_bound_int"]
        )
    if prove and x.num_customers <= 25 and left["best_bound_int"] is not None:
        result["exhaustive"] = enumerate_small(
            x, left["metadata"]["proof_data"], left["best_bound_int"]
        )
    if prove:
        # Always confirm each distinct outcome, including a possibly better solution
        # from the other solver, against an independently reconstructed arc model.
        costs = {}
        for row in (left, right):
            if row["routes"]:
                value = fixed_model_cost(x, row["routes"], row["seed"])
                require(value == row["objective_int"], "Cross-model objective conflict")
                costs[row["algorithm"]] = value
        result["fixed_arc_costs"] = costs
    if result["comparison"] == "different_feasible":
        require(any(r["status"] == "FEASIBLE" for r in observations), "Conflicting optima")
    result.update(instance_id=x.instance_id, scale=x.scale, split=left["split"])
    return result


def enumerate_small(x: Instance, evidence: Row, lower: int) -> Row:
    """Fresh exhaustive check for 10/25 customers, without the native search code.

    Generate every legal ordering. For a possible counterexample keep all
    columns whose individual excess fits the total slack. The final recursion
    ignores excess and prices completely and minimizes original integer cost.
    """
    from functools import lru_cache

    unit = 100000
    p = evidence["prices"]["p"]
    correction = evidence["corrections"]
    fees = evidence["prices"]["fees"]
    cap = x.vehicle_capacity
    n = x.num_customers
    require(n <= 25, "Only small exhaustive verification")
    load = sum(c.demand for c in x.nodes[1:])
    vehicles = min(x.max_vehicles, n)
    first = (load + cap - 1) // cap
    base = (
        sum(p[1:])
        + min(k * p[0] for k in range(first, vehicles + 1))
        + sum(correction)
        - sum(t[3] for t in fees)
    )
    require(base == evidence["base"], "Invalid price identity")
    slack = unit * (lower - 1) - base
    d = x.distance_matrix_int
    columns: dict[int, int] = {}
    checked = 0

    def expand(prev: int, mask: int, t: int, q: int, cost: int, price: int, delta: int) -> None:
        nonlocal checked
        if mask and t + d[prev][0] <= x.depot.due_date_int:
            checked += 1
            total = cost + d[prev][0]
            surcharge = sum(
                w
                for a, b, c, w in fees
                if int(bool(mask & (1 << a)))
                + int(bool(mask & (1 << b)))
                + int(bool(mask & (1 << c)))
                >= 2
            )
            excess = unit * total - price - p[0] + surcharge - delta
            require(excess >= 0, "A feasible route invalidates the integer dual bound")
            if excess <= slack:
                columns[mask] = min(total, columns.get(mask, total))
        for j, node in enumerate(x.nodes[1:], 1):
            if mask & (1 << j) or q + node.demand > cap:
                continue
            start = max(t + d[prev][j], node.ready_time_int)
            finish = start + node.service_time_int
            if start <= node.due_date_int and finish <= x.depot.due_date_int:
                expand(
                    j,
                    mask | (1 << j),
                    finish,
                    q + node.demand,
                    cost + d[prev][j],
                    price + p[j],
                    delta if mask else correction[j - 1],
                )

    expand(0, 0, x.depot.ready_time_int, 0, 0, 0, 0)
    options = {j: [(m, v) for m, v in columns.items() if m & (1 << j)] for j in range(1, n + 1)}
    order = sorted(options, key=lambda j: len(options[j]))

    @lru_cache(maxsize=500000)
    def min_cost(unserved: int, available: int) -> int:
        if not unserved:
            return 0
        if not available:
            return lower
        j = next(i for i in order if unserved & (1 << i))
        return min(
            (
                c + min_cost(unserved ^ m, available - 1)
                for m, c in options[j]
                if (m & unserved) == m
            ),
            default=lower,
        )

    require(
        min_cost((1 << (n + 1)) - 2, vehicles) >= lower,
        "Independent partition refutes claimed bound",
    )
    return dict(routes=checked, sets=len(columns), states=min_cost.cache_info().misses)
