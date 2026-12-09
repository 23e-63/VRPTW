"""蚁群算法（ACO）主求解器。

核心参数与对照开关：
- 每轮 num_ants=10 只蚂蚁根据距离启发式（beta）与信息素（alpha）抽样构造可行路线；
- update_pheromone=True：按 evaporation_rate=0.2 蒸发并强化本轮最好路线；
- update_pheromone=False（对照组）：保持固定等量信息素，
  严格保留相同距离偏好、候选规则、种子与构造尝试预算。
"""

from __future__ import annotations

from typing import Any

from vrptw.core.schema import Instance, SolveResult
from vrptw.solvers.base import TraceCallback
from vrptw.solvers.registry import register_solver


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
        raise NotImplementedError("TODO: 实现 ACO 主算法及 fixed_uniform_pheromone 对照开关。")
