"""Pure ACO with a shared construction policy and three reinforcement strategies."""

import math
from random import Random
from time import perf_counter
from typing import Any

from vrptw.core.schema import (
    Instance,
    SolveResult,
    SolveStatus,
    StopReason,
    TracePoint,
    freeze_routes,
)
from vrptw.solvers.base import TraceCallback
from vrptw.solvers.registry import register_solver

from .config import ACOConfig
from .construction import Solution, construct
from .pheromone import PheromoneTable
from .strategies import reinforce


@register_solver("aco")
class ACOSolver:
    algorithm_name = "aco"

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
        # A rounded-down deadline could report a timeout before the budget elapsed.
        if deadline - start < budget_sec:
            deadline = math.nextafter(deadline, math.inf)
        cfg = ACOConfig(**config)
        table = PheromoneTable(
            len(instance.nodes), cfg.initial_pheromone, cfg.evaporation_rate, cfg.update_pheromone
        )
        rng = Random(seed)
        best: Solution | None = None
        first_time = best_time = None
        rounds = attempts = failures = interrupted = 0
        reason = StopReason.TIME_LIMIT
        scale = instance.quantization.scale_factor
        while True:
            current: Solution | None = None
            for _ in range(cfg.num_ants):
                if (now := perf_counter()) >= deadline:
                    break
                attempts += 1
                try:
                    sol = construct(instance, cfg, table, rng, deadline)
                except TimeoutError:
                    now = perf_counter()
                    interrupted += 1
                    break
                if (now := perf_counter()) >= deadline:
                    interrupted += 1
                    break
                if sol is None:
                    failures += 1
                    continue
                if current is None or sol < current:
                    current = sol
                if best is None or sol[0] < best[0]:
                    best_time = now - start
                    event = "first_feasible" if first_time is None else "improvement"
                    if first_time is None:
                        first_time = best_time
                    if trace_callback:
                        trace_callback(
                            TracePoint(
                                best_time,
                                rounds + 1,
                                sol[0],
                                sol[0] / scale,
                                len(sol[1]),
                                freeze_routes(sol[1]),
                                event,
                            )
                        )
                if best is None or sol < best:
                    best = sol
                # Keep a timely solution even if its callback exhausted the budget.
                if (now := perf_counter()) >= deadline:
                    break
            else:
                if (now := perf_counter()) >= deadline:
                    break
                reinforce(table, cfg, current, best)
                # Attempts count immediately. A round includes its reinforcement.
                if (now := perf_counter()) >= deadline:
                    break
                rounds += 1
                if rounds == cfg.max_iterations:
                    reason = StopReason.ITER_LIMIT
                    break
                continue
            break
        return SolveResult(
            algorithm="aco",
            variant=cfg.strategy,
            status=SolveStatus.FEASIBLE if best else SolveStatus.UNKNOWN,
            stop_reason=reason,
            routes=best[1] if best else None,
            objective_int=best[0] if best else None,
            total_distance=best[0] / scale if best else None,
            num_vehicles=len(best[1]) if best else None,
            solve_time_sec=perf_counter() - start,
            iterations=rounds,
            metadata=dict(
                # The runner times the entire call, including return overhead.
                stop_decision_sec=now - start,
                attempts=attempts,
                failures=failures,
                interrupted=interrupted,
                first_feasible_sec=first_time,
                best_sec=best_time,
            ),
        )
