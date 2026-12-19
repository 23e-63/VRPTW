"""Random, distance-contribution and spatiotemporal removal operators."""

from __future__ import annotations

import random
from itertools import pairwise

from vrptw.core.schema import Instance, Route
from vrptw.solvers._insertion import check_deadline


def _without(routes: list[Route], removed: set[int]) -> list[Route]:
    remaining = ([customer for customer in route if customer not in removed] for route in routes)
    return [route for route in remaining if route]


def _rank_index(size: int, rng: random.Random) -> int:
    return int(size * rng.random() ** 3)


def remove_random(
    routes: list[Route],
    num_remove: int,
    rng: random.Random,
) -> tuple[list[Route], list[int]]:
    """随机移除 num_remove 个客户，返回 (部分解路线, 被移除客户列表)。"""
    population = sorted(customer for route in routes for customer in route)
    removed = rng.sample(population, num_remove)
    return _without(routes, set(removed)), removed


def remove_high_distance(
    instance: Instance,
    routes: list[Route],
    num_remove: int,
    rng: random.Random,
    *,
    deadline: float = float("inf"),
) -> tuple[list[Route], list[int]]:
    """Prefer the largest saving, recomputing contributions after each removal."""
    dist = instance.distance_matrix_int
    remaining = [route.copy() for route in routes]
    removed = []
    for _ in range(num_remove):
        check_deadline(deadline)
        ranked = []
        for route in remaining:
            neighbors = pairwise((0, *route, 0))
            for (before, customer), (_, after) in pairwise(neighbors):
                saving = dist[before][customer] + dist[customer][after] - dist[before][after]
                ranked.append((-saving, customer))
        ranked.sort()
        _, customer = ranked[_rank_index(len(ranked), rng)]
        removed.append(customer)
        remaining = _without(remaining, {customer})
    return remaining, removed


def related_customer_orders(
    instance: Instance, deadline: float = float("inf")
) -> dict[int, tuple[int, ...]]:
    """Rank every other customer by normalized distance plus window midpoint difference."""
    clients = range(1, instance.num_customers + 1)
    if not clients:
        return {}
    distance = instance.distance_matrix_int
    twice_midpoint = [c.ready_time_int + c.due_date_int for c in instance.nodes]
    max_distance = max(distance[i][j] for i in clients for j in clients) or 1
    max_midpoint_diff = (max(twice_midpoint[1:]) - min(twice_midpoint[1:])) or 1
    orders = {}
    for seed in clients:
        check_deadline(deadline)

        def relatedness(customer: int, seed: int = seed) -> tuple[int, int]:
            # Multiplication by the common denominator preserves exact score ties.
            d = distance[seed][customer] * max_midpoint_diff
            t = abs(twice_midpoint[seed] - twice_midpoint[customer]) * max_distance
            return d + t, customer

        orders[seed] = tuple(sorted((i for i in clients if i != seed), key=relatedness))
    return orders


def remove_related(
    routes: list[Route],
    num_remove: int,
    rng: random.Random,
    orders: dict[int, tuple[int, ...]],
) -> tuple[list[Route], list[int]]:
    if num_remove == 0:
        return [route.copy() for route in routes], []
    population = sorted(customer for route in routes for customer in route)
    seed = rng.choice(population)
    available = set(population)
    ranked = [customer for customer in orders[seed] if customer in available]
    removed = [seed]
    for _ in range(num_remove - 1):
        removed.append(ranked.pop(_rank_index(len(ranked), rng)))
    return _without(routes, set(removed)), removed
