"""Incumbent tracker for the small subset-DP regression solver."""

from time import perf_counter

from vrptw.core.schema import TracePoint, freeze_routes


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
