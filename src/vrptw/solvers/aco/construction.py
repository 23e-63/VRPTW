"""One ant builds a sequence of closed routes. Times refer to service starts."""

from random import Random
from time import perf_counter

from vrptw.core.schema import Instance, Route

from .config import ACOConfig
from .pheromone import PheromoneTable

Solution = tuple[int, list[Route]]


def construct(
    instance: Instance, cfg: ACOConfig, table: PheromoneTable, rng: Random, deadline: float
) -> Solution | None:
    remaining = list(range(1, instance.num_customers + 1))
    routes: list[Route] = []
    matrix = instance.distance_matrix_int
    depot = instance.depot
    cost = 0
    while remaining:
        if len(routes) >= instance.max_vehicles:
            return None
        route: Route = []
        i = load = 0
        departure = depot.ready_time_int
        while remaining:
            if perf_counter() >= deadline:
                raise TimeoutError
            choices = []
            cumulative = []
            total = 0.0
            for j in remaining:
                node = instance.nodes[j]
                if load + node.demand > instance.vehicle_capacity:
                    continue
                d = matrix[i][j]
                start = max(departure + d, node.ready_time_int)
                end = start + node.service_time_int
                if start > node.due_date_int or end + matrix[j][0] > depot.due_date_int:
                    continue
                weight = table.get(i, j) ** cfg.alpha / max(1, d) ** cfg.beta
                if cfg.gamma:
                    weight /= (1 + node.due_date_int - start) ** cfg.gamma
                total += weight
                choices.append((j, end))
                cumulative.append(total)
            if not choices:
                break
            j, departure = rng.choices(choices, cum_weights=cumulative, k=1)[0]
            remaining.remove(j)
            route.append(j)
            cost += matrix[i][j]
            load += instance.nodes[j].demand
            i = j
        if not route:
            return None
        cost += matrix[i][0]
        routes.append(route)
    return (cost, routes) if routes else None
