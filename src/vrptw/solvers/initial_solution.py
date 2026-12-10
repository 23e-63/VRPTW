"""[@yummyGiveEnergy 维护] 公共可行初解构造接口（最便宜可行插入唯一实现）。

供 @yummyGiveEnergy 的确定性启发式与 @Tr1kz7 的大邻域搜索（LNS）共同调用。
若无法将全部客户可行插入，必须显式返回未插入客户列表，不得静默丢弃客户。
"""

from __future__ import annotations

from dataclasses import dataclass

from vrptw.core.schema import Instance, Route


@dataclass(frozen=True)
class InitialSolutionResult:
    """初解构造返回结果。"""

    is_complete: bool
    routes: list[Route]
    objective_int: int | None
    unrouted_customers: list[int]


def build_cheapest_feasible_insertion(
    instance: Instance,
) -> InitialSolutionResult:
    """使用确定性最便宜可行插入构造 VRPTW 初始可行解（需固定平局处理规则）。"""
    raise NotImplementedError("TODO [@yummyGiveEnergy]: 实现确定性最便宜可行插入构造器。")
