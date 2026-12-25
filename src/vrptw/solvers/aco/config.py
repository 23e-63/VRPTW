"""Parameters shared by the solver, grid expansion and frozen benchmarks."""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class ACOConfig:
    strategy: str = "ib_aco"
    num_ants: int = 10
    alpha: float = 1.0
    beta: float = 2.0
    gamma: float = 0.0
    evaporation_rate: float = 0.2
    initial_pheromone: float = 1.0
    update_pheromone: bool = True
    mmas_min_ratio: float = 0.05
    max_iterations: int | None = None

    def __post_init__(self) -> None:
        if self.strategy not in ("ib_aco", "gb_aco", "mmas"):
            raise ValueError("Unknown ACO strategy")
        for value in (self.num_ants, self.max_iterations if self.max_iterations is not None else 1):
            if type(value) is not int or value < 1:
                raise ValueError("Expected positive integer count")
        if type(self.update_pheromone) is not bool:
            raise ValueError("Expected boolean update_pheromone")
        for x in (
            self.alpha,
            self.beta,
            self.gamma,
            self.evaporation_rate,
            self.initial_pheromone,
            self.mmas_min_ratio,
        ):
            if type(x) not in (int, float) or not math.isfinite(x) or x < 0:
                raise ValueError("Expected finite nonnegative parameters")
        if not self.initial_pheromone or not 0 < self.mmas_min_ratio <= 1:
            raise ValueError("Invalid initial pheromone or MMAS bounds")
        if self.evaporation_rate > 1 or (self.update_pheromone and not self.evaporation_rate):
            raise ValueError("Enabled evaporation requires 0 < rho <= 1")
