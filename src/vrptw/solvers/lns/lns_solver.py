"""大邻域搜索（LNS）主求解器。

从 solvers/initial_solution.py 构造的可行初解出发：
- destroy_mode="alternating"：交替使用随机移除与高距离贡献移除；
- destroy_mode="random"（对照组）：仅使用纯随机移除；
两组锁定同一初解快照、移除数量公式 max(1, n // 10)、修复次序、平局规则、失败回退与预算。
"""

from __future__ import annotations

from typing import Any

from vrptw.core.schema import Instance, SolveResult
from vrptw.solvers.base import TraceCallback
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
        raise NotImplementedError("TODO: 实现基于初解的 LNS 迭代破坏-修复主循环。")
