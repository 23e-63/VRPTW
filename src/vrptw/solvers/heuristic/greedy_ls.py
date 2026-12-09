"""确定性启发式主求解器（最便宜可行插入 + 局部搜索）。

执行流程：
1. 调用 solvers/initial_solution.py 构造最便宜可行插入初解；
2. 进入局部搜索前将初解路线与耗时写入 SolveResult.stage_snapshots["initial"]
   （供主日志直接取数对照）；
3. 调用 local_search.py 改进并记录改善轨迹与最终结果。
"""

from __future__ import annotations

from typing import Any

from vrptw.core.schema import Instance, SolveResult
from vrptw.solvers.base import TraceCallback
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
        raise NotImplementedError("TODO: 串联初解构造、阶段快照保存与局部搜索。")
