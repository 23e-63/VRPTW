"""信息素矩阵管理（支持正常蒸发+本轮最优强化，以及对照用的固定等量信息素模式）。"""

from __future__ import annotations

from vrptw.core.schema import Route


class PheromoneTable:
    """维护节点间信息素水平，并在对照模式下保持全弧等量不变。"""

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

    def get(self, u: int, v: int) -> float:
        """读取有向弧 (u, v) 当前信息素值。"""
        raise NotImplementedError("TODO: 实现信息素读取。")

    def update(self, best_routes: list[Route], best_objective_int: int) -> None:
        """按 evaporation_rate 蒸发并强化本轮最优路线；update_enabled=False 时保持原值不变。"""
        raise NotImplementedError("TODO: 实现信息素蒸发与本轮最优强化逻辑。")
