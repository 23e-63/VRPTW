"""[@Tr1kz7 负责] LNS 修复算子（优先插回可行位置最紧张的客户）。"""

from __future__ import annotations

from vrptw.core.schema import Instance, Route


def repair_most_constrained_first(
    instance: Instance,
    partial_routes: list[Route],
    removed_customers: list[int],
) -> tuple[bool, list[Route], int | None]:
    """按可行插入位置最少优先的顺序插回被移除客户（固定平局规则）。

    Returns:
        (is_success, repaired_routes, objective_int)
    """
    raise NotImplementedError("TODO [@Tr1kz7]: 实现可行位置最紧张优先插回修复算子。")
