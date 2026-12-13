"""Exact VRPTW via elementary-route labels, LP dual bounds and set partition DP."""

from __future__ import annotations

import math
from functools import lru_cache
from subprocess import TimeoutExpired
from time import perf_counter
from typing import Any

from vrptw.core.schema import Instance, SolveResult, SolveStatus, StopReason
from vrptw.solvers.base import TraceCallback
from vrptw.solvers.registry import register_solver

from .common import Incumbent, clusters
from .pricing import SCALE, Pool, SearchLimit, build_pricer, price


class SeedFailure(Exception):
    """Seed infeasibility gives no information about the full problem."""


def remaining(deadline: float) -> float:
    seconds = deadline - perf_counter()
    if seconds <= 0:
        raise TimeoutError
    return seconds


def partition(pool: Pool, n: int, k: int, deadline: float):
    by_node: list[list[int]] = [[] for _ in range(n)]
    for mask, (_, route) in pool.items():
        for j in route:
            by_node[j - 1].append(mask)
    order = sorted(range(n), key=lambda i: len(by_node[i]))
    for row in by_node:
        row.sort(key=lambda m: (-m.bit_count(), m))

    @lru_cache(None)
    def choose(left, available):
        if not left:
            return 0, ()
        if not available:
            return math.inf, ()
        remaining(deadline)
        if choose.cache_info().currsize >= 800000:
            raise SearchLimit("partition limit")
        j = next(i for i in order if 1 << i & left)
        best = math.inf
        selected = ()
        for m in by_node[j]:
            if m & left != m:
                continue
            tail, other = choose(left ^ m, available - 1)
            if tail + pool[m][0] < best:
                best = tail + pool[m][0]
                selected = (m,) + other
        return best, selected

    cost, idx = choose((1 << n) - 1, k)
    return cost, [pool[i][1] for i in idx], choose.cache_info().currsize


def small_pool(inst: Instance, deadline: float) -> Pool:
    """For small inputs enumerate every feasible subset with Pareto labels."""
    pool: Pool = {}
    labels: dict[tuple[int, int], list[tuple[int, int]]] = {}
    d = inst.distance_matrix_int

    def visit(i, seen, t, load, cost, route):
        remaining(deadline)
        key = seen, i
        state = labels.setdefault(key, [])
        if any(a <= t and b <= cost for a, b in state):
            return
        state[:] = [(a, b) for a, b in state if a < t or b < cost]
        state.append((t, cost))
        if seen and t + d[i][0] <= inst.depot.due_date_int:
            total = cost + d[i][0]
            if seen not in pool or total < pool[seen][0]:
                pool[seen] = total, route
        for j, c in enumerate(inst.nodes[1:], 1):
            bit = 1 << (j - 1)
            start = max(t + d[i][j], c.ready_time_int)
            if (
                not seen & bit
                and load + c.demand <= inst.vehicle_capacity
                and start <= c.due_date_int
            ):
                visit(
                    j,
                    seen | bit,
                    start + c.service_time_int,
                    load + c.demand,
                    cost + d[i][j],
                    route + [j],
                )

    visit(0, 0, inst.depot.ready_time_int, 0, 0, [])
    return pool


def optimize(inst, deadline, inc, meta, limit):
    from ortools.linear_solver import pywraplp  # type: ignore[import-untyped]

    n = inst.num_customers
    groups = clusters(inst)
    pool = price(inst, [0] * n, 0, 0, 0, remaining(deadline), groups)
    masks = [sum(1 << (i - 1) for i in g) for g in groups]
    if len(groups) > inst.max_vehicles or any(m not in pool for m in masks):
        raise SeedFailure("No geographic seed cover")
    seed = [pool[m] for m in masks]
    upper = sum(c for c, r in seed)
    inc.update(upper, [r for c, r in seed])
    meta.update(seed_cost=upper, seed_columns=len(pool))
    # A restricted LP only proposes weights. Flooring and global integer
    # separation below are what make the resulting bound safe.
    lp = pywraplp.Solver.CreateSolver("GLOP")
    weights = [lp.NumVar(-30, 55, str(i)) for i in range(n)]
    vehicle = lp.NumVar(0, 35, "vehicle")
    deviations = []
    for group, (cost, _) in zip(groups, seed, strict=True):
        for j in group:
            dev = lp.NumVar(0, 100, "")
            deviations.append(dev)
            diff = weights[j - 1] + (vehicle - cost) / len(group)
            lp.Add(dev >= diff)
            lp.Add(dev >= -diff)
    kmin = math.ceil(sum(c.demand for c in inst.nodes[1:]) / inst.vehicle_capacity)
    lp.Maximize(sum(weights) + kmin * vehicle - 0.0001 * sum(deviations))
    for it in range(limit):
        for cost, route in pool.values():
            con = lp.RowConstraint(-lp.infinity(), cost, "")
            for j in route:
                con.SetCoefficient(weights[j - 1], 1)
            con.SetCoefficient(vehicle, 1)
        lp.SetTimeLimit(max(1, int(remaining(deadline) * 1000)))
        if lp.Solve() != lp.OPTIMAL:
            raise TimeoutError
        prices = [math.floor(v.solution_value() * SCALE + 1e-6) for v in weights]
        bonus = max(0, math.floor(vehicle.solution_value() * SCALE + 1e-6))
        pool = price(inst, prices, bonus, -1, 1, remaining(deadline))
        meta["pricing_rounds"] = it + 1
        if not pool:
            break
    else:
        raise SearchLimit("pricing iteration limit")
    lower = sum(prices) + kmin * bonus
    meta.update(prices_milli=prices, vehicle_price_milli=bonus, lower_milli=lower)
    # All reduced costs and extra vehicle charges are nonnegative. Each route
    # of a solution <= target therefore has reduced cost <= target - lower.
    for target in range((lower + SCALE - 1) // SCALE, upper + 1):
        meta["proved_bound"] = target
        eligible = price(inst, prices, bonus, target * SCALE - lower, 2, remaining(deadline))
        cost, routes, count = partition(eligible, n, inst.max_vehicles, deadline)
        meta.update(eligible=len(eligible), partition_states=count)
        if cost == target:
            inc.update(cost, routes)
            return
    raise RuntimeError("Pricing and feasible upper bound disagree")


@register_solver("exact_dp")
class OptimizedDPSolver:
    algorithm_name = "exact_dp"

    def prepare(self, inst: Instance) -> None:
        if inst.num_customers > 10:
            from ortools.linear_solver import pywraplp  # type: ignore[import-untyped]

            _ = pywraplp.Solver
            build_pricer()

    def solve(
        self,
        instance: Instance,
        budget_sec: float,
        seed: int,
        config: dict[str, Any],
        trace_callback: TraceCallback | None = None,
        start_time: float | None = None,
    ) -> SolveResult:
        start = perf_counter() if start_time is None else start_time
        deadline = start + budget_sec
        inc = Incumbent(instance, start, trace_callback)
        meta: dict[str, Any] = {}
        n = instance.num_customers
        if not n:
            raise ValueError("Empty instance")
        reason = StopReason.PROVEN_OPTIMAL
        try:
            remaining(deadline)
            if (
                instance.max_vehicles <= 0
                or any(c.demand > instance.vehicle_capacity for c in instance.nodes[1:])
                or sum(c.demand for c in instance.nodes[1:])
                > instance.vehicle_capacity * instance.max_vehicles
            ):
                status = SolveStatus.INFEASIBLE
            elif n <= 10:
                pool = small_pool(instance, deadline)
                cost, routes, count = partition(pool, n, instance.max_vehicles, deadline)
                meta.update(eligible=len(pool), partition_states=count)
                if routes:
                    inc.update(cost, routes)
                    status = SolveStatus.OPTIMAL
                else:
                    status = SolveStatus.INFEASIBLE
            else:
                self.prepare(instance)
                optimize(instance, deadline, inc, meta, int(config.get("max_iterations", 150)))
                status = SolveStatus.OPTIMAL
        except SeedFailure as exc:
            reason, status = StopReason.INIT_FAILED, SolveStatus.UNKNOWN
            meta["detail"] = str(exc)
        except (TimeoutError, TimeoutExpired, SearchLimit) as exc:
            reason = (
                StopReason.ITER_LIMIT if isinstance(exc, SearchLimit) else StopReason.TIME_LIMIT
            )
            meta["detail"] = str(exc)
            status = SolveStatus.FEASIBLE if inc.routes else SolveStatus.UNKNOWN
        if status == SolveStatus.INFEASIBLE:
            reason = StopReason.PROVEN_INFEASIBLE
        bound = inc.value if status == SolveStatus.OPTIMAL else meta.get("proved_bound")
        return SolveResult(
            self.algorithm_name,
            "optimized",
            status,
            reason,
            inc.routes,
            inc.value,
            inc.value / inc.factor if inc.value is not None else None,
            len(inc.routes) if inc.routes else None,
            perf_counter() - start,
            bound,
            bound / inc.factor if bound is not None else None,
            meta.get("pricing_rounds"),
            metadata=meta,
        )
