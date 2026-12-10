"""[@yummyGiveEnergy 负责] 确定性局部搜索算子：路线内 2-opt、客户跨路线 relocate 与 swap。

注意固定遍历次序与平局处理规则，保证完全确定性与可复查性。
"""

from __future__ import annotations

from vrptw.core.schema import Instance, Route


def improve_with_local_search(
    instance: Instance,
    initial_routes: list[Route],
    budget_sec: float,
    operators: list[str] | None = None,
    start_time: float | None = None,
) -> tuple[list[Route], int, int]:
    """依次应用 2-opt / relocate / swap 改进可行路线。

    Returns:
        (best_routes, best_objective_int, iterations)
    """
    raise NotImplementedError(
        "TODO [@yummyGiveEnergy]: 实现 2-opt、跨路线 relocate 与 swap 确定性局部搜索。"
    )
