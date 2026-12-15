"""Directed trails, including both depot arcs."""

from vrptw.core.schema import Route


class PheromoneTable:
    def __init__(
        self,
        num_nodes: int,
        initial_value: float = 1.0,
        evaporation_rate: float = 0.2,
        update_enabled: bool = True,
    ) -> None:
        self.num_nodes = num_nodes
        self.initial_value = initial_value
        self.evaporation_rate = evaporation_rate
        self.update_enabled = update_enabled
        self._values = [[initial_value] * num_nodes for _ in range(num_nodes)]
        self._bounded = False

    def get(self, u: int, v: int) -> float:
        return self._values[u][v]

    def update(
        self,
        best_routes: list[Route],
        best_objective_int: int,
        bounds: tuple[float, float] | None = None,
    ) -> None:
        if not self.update_enabled:
            return
        lo, hi = bounds or (1e-12, float("inf"))
        if bounds and not self._bounded:
            self._values = [[hi] * self.num_nodes for _ in range(self.num_nodes)]
            self._bounded = True
        decay = 1 - self.evaporation_rate
        delta = 1 / max(1, best_objective_int)
        arcs = {
            (u, v) for route in best_routes for u, v in zip([0, *route], [*route, 0], strict=True)
        }
        for i, row in enumerate(self._values):
            for j, current in enumerate(row):
                value = current * decay
                if (i, j) in arcs:
                    value += delta
                row[j] = min(hi, max(lo, value))
