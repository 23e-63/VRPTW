"""确定性启发式主求解器（最便宜可行插入 + 局部搜索）。

执行流程：
1. 调用 solvers/initial_solution.py 构造最便宜可行插入初解；
2. 进入局部搜索前将初解路线与耗时写入 SolveResult.stage_snapshots["initial"]
   （供主日志直接取数对照）；
3. 调用 local_search.py 改进并记录改善轨迹与最终结果。
"""

from __future__ import annotations

from time import perf_counter
from typing import Any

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
from vrptw.solvers.base import TraceCallback
from vrptw.solvers.heuristic.local_search import improve_with_local_search
from vrptw.solvers.initial_solution import build_cheapest_feasible_insertion
from vrptw.solvers.registry import register_solver


@register_solver("heuristic")
class HeuristicSolver:
    algorithm_name = "heuristic"

    def solve(
        self,
        instance: Instance,
        budget_sec: float,
        seed: int,
        config: dict[str, Any],
        trace_callback: TraceCallback | None = None,
        start_time: float | None = None,
    ) -> SolveResult:
        if instance.num_customers == 0:
            raise ValueError("Heuristic solver requires at least one customer")

        limits = []
        for key in ("max_iterations", "max_moves"):
            value = config.get(key)
            if value is not None:
                if type(value) is not int or value < 0:
                    raise ValueError(f"{key} must be a nonnegative integer or None")
                limits.append(value)
        max_moves = min(limits, default=None)
        start = perf_counter() if start_time is None else start_time
        deadline = start + budget_sec
        variant = "insertion_plus_ls"
        factor = instance.quantization.scale_factor
        initial = build_cheapest_feasible_insertion(instance, deadline=deadline)
        initial_time = perf_counter() - start
        if initial.objective_int is None:
            return SolveResult(
                self.algorithm_name,
                variant,
                SolveStatus.UNKNOWN,
                StopReason.TIME_LIMIT if initial_time >= budget_sec else StopReason.INIT_FAILED,
                None,
                None,
                None,
                None,
                initial_time,
                metadata={"unrouted_customers": initial.unrouted_customers},
            )

        snapshots = {}
        if config.get("record_initial_snapshot", True):
            snapshots["initial"] = StageSnapshot(
                "initial",
                freeze_routes(initial.routes),
                initial.objective_int,
                initial.objective_int / factor,
                len(initial.routes),
                initial_time,
            )

        def record(routes: list[Route], objective: int, iteration: int) -> None:
            if trace_callback is not None:
                trace_callback(
                    TracePoint(
                        perf_counter() - start,
                        iteration,
                        objective,
                        objective / factor,
                        len(routes),
                        freeze_routes(routes),
                        "improvement" if iteration else "first_feasible",
                    )
                )

        record(initial.routes, initial.objective_int, 0)
        routes, objective, iterations = improve_with_local_search(
            instance,
            initial.routes,
            budget_sec,
            config.get("local_search_ops"),
            start,
            on_improvement=record if trace_callback is not None else None,
            move_selection=config.get("move_selection", "first"),
            max_moves=max_moves,
        )
        finished = perf_counter()
        if finished >= deadline:
            reason = StopReason.TIME_LIMIT
        elif max_moves is not None and iterations >= max_moves:
            reason = StopReason.ITER_LIMIT
        else:
            reason = StopReason.LOCAL_OPTIMUM
        return SolveResult(
            self.algorithm_name,
            variant,
            SolveStatus.FEASIBLE,
            reason,
            routes,
            objective,
            objective / factor,
            len(routes),
            finished - start,
            iterations=iterations,
            stage_snapshots=snapshots,
        )
