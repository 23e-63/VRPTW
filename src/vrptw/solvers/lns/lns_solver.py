"""Large neighborhood search with simulated-annealing acceptance."""

from __future__ import annotations

import math
import random
from fractions import Fraction
from time import perf_counter
from typing import Any

from vrptw.core.distance import dequantize_value
from vrptw.core.schema import (
    Instance,
    Route,
    SolveResult,
    SolveStatus,
    StageSnapshot,
    StopReason,
    TracePoint,
    freeze_routes,
)
from vrptw.solvers._insertion import check_deadline
from vrptw.solvers.base import TraceCallback
from vrptw.solvers.initial_solution import build_cheapest_feasible_insertion
from vrptw.solvers.lns.destroy import (
    related_customer_orders,
    remove_high_distance,
    remove_random,
    remove_related,
)
from vrptw.solvers.lns.repair import repair_most_constrained_first
from vrptw.solvers.registry import register_solver


@register_solver("lns")
class LNSSolver:
    algorithm_name = "lns"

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
        mode = config.get("destroy_mode", "alternating")
        if mode not in ("alternating", "random", "high_distance", "related"):
            raise ValueError(f"Unknown LNS destroy_mode: {mode}")
        if config.get("repair_mode", "most_constrained_first") != "most_constrained_first":
            raise ValueError("LNS requires the most_constrained_first repair mode")
        if not config.get("rollback_on_repair_failure", True):
            raise ValueError("LNS requires rollback after failed repair")
        ratio = Fraction(str(config.get("remove_ratio", 0.10)))
        minimum = config.get("min_remove_count", 1)
        limit = config.get("max_iterations")
        if not 0 < ratio <= 1 or type(minimum) is not int or minimum < 1:
            raise ValueError("LNS requires 0 < remove_ratio <= 1 and positive min_remove_count")
        if limit is not None and (type(limit) is not int or limit < 0):
            raise ValueError("LNS max_iterations must be a nonnegative integer")
        n = instance.num_customers
        num_remove = min(n, max(minimum, math.floor(ratio * n)))

        try:
            check_deadline(deadline)
            initial = build_cheapest_feasible_insertion(instance, deadline=deadline)
        except TimeoutError:
            return SolveResult(
                "lns",
                mode,
                SolveStatus.UNKNOWN,
                StopReason.TIME_LIMIT,
                None,
                None,
                None,
                None,
                perf_counter() - start,
                iterations=0,
            )
        search_start = perf_counter()
        if not initial.is_complete or initial.objective_int is None:
            reason = StopReason.TIME_LIMIT if search_start >= deadline else StopReason.INIT_FAILED
            return SolveResult(
                "lns",
                mode,
                SolveStatus.UNKNOWN,
                reason,
                None,
                None,
                None,
                None,
                search_start - start,
                iterations=0,
                metadata={"unrouted_customers": initial.unrouted_customers},
            )

        elapsed = search_start - start
        best_routes = current_routes = initial.routes
        best_cost = current_cost = initial.objective_int
        initial_stage = StageSnapshot(
            "initial",
            freeze_routes(best_routes),
            best_cost,
            dequantize_value(best_cost, instance.quantization),
            len(best_routes),
            elapsed,
        )

        def emit(routes: list[Route], cost: int, iteration: int, t: float, event: str) -> None:
            if trace_callback is not None:
                trace_callback(
                    TracePoint(
                        t,
                        iteration,
                        cost,
                        dequantize_value(cost, instance.quantization),
                        len(routes),
                        freeze_routes(routes),
                        event,
                    )
                )

        emit(best_routes, best_cost, 0, elapsed, "first_feasible")
        rng = random.Random(seed)
        destroy_rng = random.Random(rng.getrandbits(64))
        acceptance_rng = random.Random(rng.getrandbits(64))
        initial_temperature = 0.01 * max(1, best_cost) / math.log(2)
        iterations = failures = accepted = accepted_worse = improvements = 0
        operator_counts = dict(random=0, high_distance=0, related=0)
        best_elapsed = elapsed

        try:
            orders = related_customer_orders(instance, deadline) if mode == "related" else {}
            while num_remove:
                check_deadline(deadline)
                if limit is not None and iterations >= limit:
                    stop = StopReason.ITER_LIMIT
                    break
                operator = mode
                if mode == "alternating":
                    operator = "high_distance" if iterations % 2 else "random"
                if operator == "random":
                    partial, removed = remove_random(current_routes, num_remove, destroy_rng)
                elif operator == "high_distance":
                    partial, removed = remove_high_distance(
                        instance,
                        current_routes,
                        num_remove,
                        destroy_rng,
                        deadline=deadline,
                    )
                else:
                    partial, removed = remove_related(
                        current_routes, num_remove, destroy_rng, orders
                    )
                success, candidate, cost = repair_most_constrained_first(
                    instance,
                    partial,
                    removed,
                    deadline=deadline,
                )
                now = perf_counter()
                if now >= deadline:
                    raise TimeoutError("Search budget exhausted")
                iterations += 1
                operator_counts[operator] += 1
                if not success or cost is None:
                    failures += 1
                    continue

                increase = cost - current_cost
                progress = (now - search_start) / (deadline - search_start)
                temperature = initial_temperature * 0.01**progress
                if increase <= 0 or acceptance_rng.random() < math.exp(-increase / temperature):
                    accepted += 1
                    accepted_worse += int(increase > 0)
                    current_routes, current_cost = candidate, cost
                if cost < best_cost:
                    best_routes, best_cost = candidate, cost
                    improvements += 1
                    best_elapsed = now - start
                    emit(best_routes, best_cost, iterations, best_elapsed, "improvement")
            else:
                stop = StopReason.LOCAL_OPTIMUM
        except TimeoutError:
            stop = StopReason.TIME_LIMIT

        emit(best_routes, best_cost, iterations, perf_counter() - start, "final")
        return SolveResult(
            algorithm="lns",
            variant=mode,
            status=SolveStatus.FEASIBLE,
            stop_reason=stop,
            routes=best_routes,
            objective_int=best_cost,
            total_distance=dequantize_value(best_cost, instance.quantization),
            num_vehicles=len(best_routes),
            solve_time_sec=perf_counter() - start,
            iterations=iterations,
            stage_snapshots={"initial": initial_stage},
            metadata={
                "remove_count": num_remove,
                "operator_counts": operator_counts,
                "repair_failures": failures,
                "accepted_moves": accepted,
                "accepted_worse_moves": accepted_worse,
                "improvements": improvements,
                "time_to_best_sec": best_elapsed,
            },
        )
