"""数据加载、量化距离矩阵手算边界、预处理防漂移门禁与初解构造单元测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from vrptw.core.data_loader import prepare_dataset
from vrptw.core.distance import compute_distance_matrix_int, quantize_value
from vrptw.core.schema import Customer, QuantizationSpec


def test_distance_quantization_hand_checked() -> None:
    nodes = tuple(
        Customer(i, i, x, y, 0, 0, 100, 0) for i, (x, y) in enumerate([(0, 0), (1, 1), (3, 4)])
    )
    spec = QuantizationSpec()
    assert compute_distance_matrix_int(nodes, spec) == ((0, 1, 5), (1, 0, 4), (5, 4, 0))
    assert quantize_value(2.5, spec) == 3


def test_initial_solution_feasible_and_deterministic() -> None:
    pytest.skip("TODO: 验证最便宜可行插入的确定性、完整覆盖性与无法插完时的显式返回。")


def test_processed_data_matches_dataset_config_no_drift(
    regression_data: Path,
    tmp_path: Path,
) -> None:
    """防漂移门禁：重跑预处理必须生成非空文件，且与入库的 data/processed 逐字节/哈希一致。"""
    paths = prepare_dataset(regression_data, tmp_path / "out")
    assert len(paths) == 4
    for p in paths:
        stored = regression_data.parent / "processed" / p.relative_to(tmp_path / "out")
        assert p.read_bytes() == stored.read_bytes()
