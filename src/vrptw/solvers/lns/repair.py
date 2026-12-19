"""[@Tr1kz7 负责] LNS 修复算子（优先插回可行位置最紧张的客户）。"""

from __future__ import annotations

from vrptw.core.schema import Instance, Route
from vrptw.solvers._insertion import Insertion, InsertionPlan, check_deadline


def repair_most_constrained_first(
    instance: Instance,
    partial_routes: list[Route],
    removed_customers: list[int],
    *,
    deadline: float = float("inf"),
) -> tuple[bool, list[Route], int | None]:
    """按可行插入位置最少优先的顺序插回被移除客户（固定平局规则）。

    Returns:
        (is_success, repaired_routes, objective_int)
    """
    plan = InsertionPlan(instance, partial_routes)
    remaining = sorted(removed_customers)
    while remaining:
        best: tuple[int, int, int, Insertion] | None = None
        for customer in remaining:
            check_deadline(deadline)
            count, position = plan.best_insertion(customer)
            if position is None:
                return False, partial_routes, None
            candidate = count, instance.nodes[customer].due_date_int, customer, position
            if best is None or candidate < best:
                best = candidate
        check_deadline(deadline)
        assert best is not None
        _, _, customer, position = best
        plan.insert(customer, position)
        remaining.remove(customer)

    if not plan.feasible():
        return False, partial_routes, None
    routes, objective = plan.result()
    return True, routes, objective
