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
    errors = []
    seen = set()
    cost = 0
    matrix = instance.distance_matrix_int
    if not routes or len(routes) > instance.max_vehicles:
        errors.append("vehicle count")
    for route in routes or []:
        if not route:
            errors.append("empty route")
            continue
        last = load = 0
        t = instance.depot.ready_time_int
        for i in route:
            if type(i) is not int or not 1 <= i <= instance.num_customers:
                errors.append("invalid customer")
                continue
            if i in seen:
                errors.append(f"duplicate customer {i}")
            seen.add(i)
            node = instance.nodes[i]
            load += node.demand
            cost += matrix[last][i]
            t = max(t + matrix[last][i], node.ready_time_int)
            if t > node.due_date_int:
                errors.append(f"time window {i}")
            t += node.service_time_int
            last = i
        cost += matrix[last][0]
        if load > instance.vehicle_capacity:
            errors.append("capacity")
        if t + matrix[last][0] > instance.depot.due_date_int:
            errors.append("late return")
    if len(seen) != instance.num_customers:
        errors.append("coverage")
    matches = None if reported_objective_int is None else reported_objective_int == cost
    if matches is False:
        errors.append("objective")
    return ValidationReport(
        not errors,
        cost,
        cost / instance.quantization.scale_factor,
        len(routes or []),
        errors,
        matches,
    )
