"""现有 10 客户动态规划封装（仅限 n <= 10，用于独立核对 CP-SAT 最优值）。

使用限制与接入要求：
1. 本算法指数复杂度，仅允许用于 num_customers <= 10 的小规模算例（超限时立即抛 ValueError）；
2. 必须覆盖多车 VRPTW（与主实验同车数上限、容量、时间窗和回仓期限语义）；
3. 使用与 Instance 相同的量化整数距离矩阵，输出可经 core.validator 校验的 routes 与 objective_int。
"""

from __future__ import annotations

from vrptw.core.schema import Instance, SolveResult

MAX_DP_CUSTOMERS = 10


def solve_dp_10(instance: Instance) -> SolveResult:
    """对 n <= 10 的 VRPTW 实例运行动态规划精确求解。"""
    if instance.num_customers > MAX_DP_CUSTOMERS:
        raise ValueError(
            f"solve_dp_10 only supports n <= {MAX_DP_CUSTOMERS}, got {instance.num_customers}."
        )
    from .optimized_dp import OptimizedDPSolver

    return OptimizedDPSolver().solve(instance, float("inf"), 42, {})
