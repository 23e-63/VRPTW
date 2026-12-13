"""[@yummyGiveEnergy 负责] 确定性局部搜索算子：路线内 2-opt、客户跨路线 relocate 与 swap。

注意固定遍历次序与平局处理规则，保证完全确定性与可复查性。
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from time import perf_counter

from vrptw.core.schema import Instance, Route
from vrptw.solvers.route_metrics import route_cost, route_is_feasible

Move = tuple[tuple[int, Route], ...]


def _two_opt(routes: list[Route]) -> Iterator[Move]:
    for index, route in enumerate(routes):
        for start in range(len(route) - 1):
            for end in range(start + 2, len(route) + 1):
                yield ((index, route[:start] + route[start:end][::-1] + route[end:]),)


def _relocate(routes: list[Route]) -> Iterator[Move]:
    for source_index, source in enumerate(routes):
        for position, customer in enumerate(source):
            shortened = source[:position] + source[position + 1 :]
            for target_index, target in enumerate(routes):
                if target_index != source_index:
                    for slot in range(len(target) + 1):
                        yield (
                            (source_index, shortened),
                            (target_index, target[:slot] + [customer] + target[slot:]),
                        )


def _swap(routes: list[Route]) -> Iterator[Move]:
    for left_index, left in enumerate(routes):
        for right_index in range(left_index + 1, len(routes)):
            right = routes[right_index]
            for first, a in enumerate(left):
                for second, b in enumerate(right):
                    yield (
                        (left_index, left[:first] + [b] + left[first + 1 :]),
                        (right_index, right[:second] + [a] + right[second + 1 :]),
                    )


_OPERATORS = {"two_opt": _two_opt, "relocate": _relocate, "swap": _swap}


def improve_with_local_search(
    instance: Instance,
    initial_routes: list[Route],
    budget_sec: float,
    operators: list[str] | None = None,
    start_time: float | None = None,
    *,
    on_improvement: Callable[[list[Route], int, int], None] | None = None,
) -> tuple[list[Route], int, int]:
    """接受首个可行的严格改善后，从第一个算子重新扫描。"""
    deadline = (perf_counter() if start_time is None else start_time) + budget_sec
    names = list(_OPERATORS) if operators is None else operators
    unknown = set(names) - _OPERATORS.keys()
    if unknown:
        raise ValueError(f"Unsupported local search operators: {sorted(unknown)}")
    routes = [route.copy() for route in initial_routes]
    costs = [route_cost(instance, route) for route in routes]
    objective = sum(costs)
    iterations = 0
    while perf_counter() < deadline:
        improved = False
        moves = (move for name in names for move in _OPERATORS[name](routes))
        for move in moves:
            if perf_counter() >= deadline:
                return routes, objective, iterations
            new_costs = [route_cost(instance, route) for _, route in move]
            delta = sum(new_costs) - sum(costs[index] for index, _ in move)
            if delta >= 0 or not all(
                route_is_feasible(instance, route) for _, route in move if route
            ):
                continue
            for (index, route), cost in zip(move, new_costs, strict=True):
                routes[index] = route
                costs[index] = cost
            costs = [cost for route, cost in zip(routes, costs, strict=True) if route]
            routes = [route for route in routes if route]
            objective += delta
            iterations += 1
            if on_improvement is not None:
                on_improvement(routes, objective, iterations)
            improved = True
            break
        if not improved:
            break
    return routes, objective, iterations
