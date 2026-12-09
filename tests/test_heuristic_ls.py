"""确定性局部搜索单元测试（路线内 2-opt、跨路线 relocate 与 swap）。"""

from __future__ import annotations

import pytest


def test_local_search_improves_or_preserves_feasibility() -> None:
    pytest.skip("TODO: 验证 2-opt、relocate、swap 输出路线经 validator 检验合法且目标不劣化。")


def test_local_search_deterministic_tie_breaking() -> None:
    pytest.skip("TODO: 构造等增益候选邻域，验证多次运行输出路线与目标完全一致。")


def test_heuristic_records_initial_stage_snapshot() -> None:
    pytest.skip(
        "TODO: 验证 HeuristicSolver 在进入局部搜索前保存独立的 stage_snapshots['initial'] 快照。"
    )
