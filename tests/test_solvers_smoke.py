"""注册表检查与端到端冒烟测试。"""

from __future__ import annotations

import pytest

from vrptw.solvers.registry import list_solvers


def test_builtin_solvers_registered() -> None:
    """验证四个主算法及独立核验器均已通过 registry.py 自注册。"""
    assert list_solvers() == ["aco", "exact_cpsat", "exact_dp", "heuristic", "lns"]


def test_all_solvers_smoke_through_batch_runner() -> None:
    pytest.skip(
        "TODO: 通过 run_experiment_batch 在小夹具上跑通 exact_dp / heuristic / aco / lns，"
        "确认全部路线通过 validator 且 runs.jsonl 与 traces.jsonl 可按 run_id 追溯。"
    )
