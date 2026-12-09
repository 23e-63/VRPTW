"""基于 OR-Tools CP-SAT 的四档规模（10/25/50/100）统一精确模型。

建模与验收要点（见 docs/interface_spec.md）：
- 仅在本文件内部按需导入 ortools；
- 使用 Instance.distance_matrix_int 同口径整数建模，核查 int64 范围；
- 选弧、仓库连通（若用 AddMultipleCircuit 需禁用客户自环）、
  出发/回仓时间变量分离、时间窗与容量约束；
- 证明最优时将 relative_gap_limit / absolute_gap_limit 设为 0；
- 按状态准确记录 OPTIMAL / FEASIBLE / INFEASIBLE / UNKNOWN 及 best_bound_int。
"""

from __future__ import annotations

from typing import Any

from vrptw.core.schema import Instance, SolveResult
from vrptw.solvers.base import TraceCallback
from vrptw.solvers.registry import register_solver


@register_solver("exact_cpsat")
class CPSATSolver:
    algorithm_name = "exact_cpsat"

    def solve(
        self,
        instance: Instance,
        budget_sec: float,
        seed: int,
        config: dict[str, Any],
        trace_callback: TraceCallback | None = None,
        start_time: float | None = None,
    ) -> SolveResult:
        raise NotImplementedError("TODO: 实现 CP-SAT VRPTW 选弧模型与回调。")
