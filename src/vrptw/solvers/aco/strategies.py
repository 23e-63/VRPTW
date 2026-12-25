"""Select reinforcement independently from ant construction."""

from .config import ACOConfig
from .construction import Solution
from .pheromone import PheromoneTable


def reinforce(
    table: PheromoneTable, cfg: ACOConfig, iteration: Solution | None, incumbent: Solution | None
) -> None:
    if incumbent is None or not cfg.update_pheromone:
        return
    cost, routes = (iteration or (0, [])) if cfg.strategy == "ib_aco" else incumbent
    bounds = None
    if cfg.strategy == "mmas":
        upper = 1 / (cfg.evaporation_rate * max(1, cost))
        bounds = (cfg.mmas_min_ratio * upper, upper)
    table.update(routes, cost, bounds)
