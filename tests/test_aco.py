"""蚁群算法（ACO）与信息素对照开关单元测试。"""

from __future__ import annotations

import pytest


def test_fixed_uniform_pheromone_never_mutates_table() -> None:
    pytest.skip(
        "TODO: 验证 PheromoneTable(update_enabled=False) 调用 update() 后全弧信息素保持初始正值。"
    )


def test_pheromone_evaporation_and_best_route_reinforcement() -> None:
    pytest.skip("TODO: 验证 evaporation_rate=0.2 蒸发系数与本轮最优路线弧的强化增量精确符合公式。")


def test_aco_seed_reproducibility() -> None:
    pytest.skip("TODO: 验证相同种子与配置下 ACOSolver（正常模式与固定信息素模式）可完全复现。")
