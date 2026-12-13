"""Shared geography for initial columns and valid capacity cuts only."""

from time import perf_counter

from vrptw.core.schema import Instance, TracePoint, freeze_routes


def clusters(inst: Instance) -> list[list[int]]:
    remaining = set(range(1, inst.num_customers + 1))
    groups = []
    while remaining:
        group = [min(remaining)]
        remaining.remove(group[0])
        for i in group:
            near = [j for j in remaining if inst.distance_matrix_int[i][j] <= 6]
            remaining.difference_update(near)
            group.extend(near)
        groups.append(sorted(group))
    return groups


class Incumbent:
    def __init__(self, instance, start, callback):
        self.start = start
        self.callback = callback
        self.factor = instance.quantization.scale_factor
        self.routes = None
        self.value = None
        self.steps = 0

    def update(self, value, routes):
        if self.value is None or value < self.value:
            self.value = value
            self.routes = routes
            self.steps += 1
            if self.callback:
                self.callback(
                    TracePoint(
                        perf_counter() - self.start,
                        self.steps,
                        value,
                        value / self.factor,
                        len(routes),
                        freeze_routes(routes),
                        "first_feasible" if self.steps == 1 else "improvement",
                    )
                )
