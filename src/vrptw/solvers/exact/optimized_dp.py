"""Regression baseline with generic elementary-route labels and set partition DP."""

from __future__ import annotations

import math
from functools import lru_cache
from time import perf_counter
from typing import Any

from vrptw.core.schema import Instance, SolveResult, SolveStatus, StopReason
from vrptw.solvers.base import TraceCallback
from vrptw.solvers.registry import register_solver

from .common import Incumbent

Pool = dict[int, tuple[int, list[int]]]


class SearchLimit(Exception):
    pass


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


@register_solver("exact_dp")
class OptimizedDPSolver:
    algorithm_name = "exact_dp"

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
            else:
                pool = small_pool(instance, deadline)
                cost, routes, count = partition(pool, n, instance.max_vehicles, deadline)
                meta.update(eligible=len(pool), partition_states=count)
                if routes:
                    inc.update(cost, routes)
                    status = SolveStatus.OPTIMAL
                else:
                    status = SolveStatus.INFEASIBLE
        except (TimeoutError, SearchLimit) as exc:
            reason = (
                StopReason.ITER_LIMIT if isinstance(exc, SearchLimit) else StopReason.TIME_LIMIT
            )
            meta["detail"] = str(exc)
            status = SolveStatus.FEASIBLE if inc.routes else SolveStatus.UNKNOWN
        if status == SolveStatus.INFEASIBLE:
            reason = StopReason.PROVEN_INFEASIBLE
        bound = inc.value if status == SolveStatus.OPTIMAL else None
        return SolveResult(
            self.algorithm_name,
            "baseline",
            status,
            reason,
            inc.routes,
            inc.value,
            inc.value / inc.factor if inc.value is not None else None,
            len(inc.routes) if inc.routes else None,
            perf_counter() - start,
            bound,
            bound / inc.factor if bound is not None else None,
            None,
            metadata=meta,
        )
