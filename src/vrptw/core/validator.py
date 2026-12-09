"""独立路线校验器。

严禁依赖任何 solvers 模块或求解器内部缓存：
仅基于只读 Instance 和客户索引路线序列，独立复算连通性、客户覆盖、车数、容量、
时间窗、回仓期限与总距离。
"""

from __future__ import annotations

from collections.abc import Sequence

from vrptw.core.schema import Instance, ValidationReport


def validate_routes(
    instance: Instance,
    routes: Sequence[Sequence[int]] | None,
    reported_objective_int: int | None = None,
) -> ValidationReport:
    """独立核验 VRPTW 路线可行性并重算量化整数目标值（兼容可变列表与冻结快照）。"""
    raise NotImplementedError(
        "TODO: 实现独立路线校验（无空路线、客户恰好访问一次、车数<=上限、"
        "载重<=容量、时间窗与回仓约束、独立重算总距离）。"
    )
