"""[@yummyGiveEnergy 维护] 公共可行初解构造接口（最便宜可行插入唯一实现）。

供 @yummyGiveEnergy 的确定性启发式与 @Tr1kz7 的大邻域搜索（LNS）共同调用。
若无法将全部客户可行插入，必须显式返回未插入客户列表，不得静默丢弃客户。
"""

from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter

from vrptw.core.schema import Instance, Route
from vrptw.solvers.route_metrics import route_cost, route_is_feasible


@dataclass(frozen=True)
class InitialSolutionResult:
    """初解构造返回结果。"""

    is_complete: bool
    routes: list[Route]
    objective_int: int | None
    unrouted_customers: list[int]


def build_cheapest_feasible_insertion(
    instance: Instance,
    *,
    deadline: float = float("inf"),
) -> InitialSolutionResult:
    """优先插入已有路线，必要时再开新路线。"""
    routes: list[Route] = []
    remaining = list(range(1, instance.num_customers + 1))
    distance = instance.distance_matrix_int

    while remaining:
        best: tuple[int, int, int, int] | None = None
        for customer in remaining:
            if perf_counter() >= deadline:
                return InitialSolutionResult(False, routes, None, remaining)
            for route_index, route in enumerate(routes):
                for position in range(len(route) + 1):
                    previous = route[position - 1] if position else 0
                    following = route[position] if position < len(route) else 0
                    delta = (
                        distance[previous][customer]
                        + distance[customer][following]
                        - distance[previous][following]
                    )
                    key = (delta, customer, route_index, position)
                    if best is None or key < best:
                        candidate = route[:position] + [customer] + route[position:]
                        if route_is_feasible(instance, candidate):
                            best = key
        if best is not None:
            _, customer, route_index, position = best
            routes[route_index].insert(position, customer)
        else:
            if len(routes) >= instance.max_vehicles:
                break
            feasible = (i for i in remaining if route_is_feasible(instance, [i]))
            seed_customer = min(
                feasible, key=lambda i: (route_cost(instance, [i]), i), default=None
            )
            if seed_customer is None:
                break
            customer = seed_customer
            routes.append([customer])
        remaining.remove(customer)

    objective = None if remaining else sum(route_cost(instance, route) for route in routes)
    return InitialSolutionResult(not remaining, routes, objective, remaining)
