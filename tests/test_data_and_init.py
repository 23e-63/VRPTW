"""数据加载、量化距离矩阵手算边界、预处理防漂移门禁与初解构造单元测试。"""

from __future__ import annotations

from pathlib import Path

import pytest


def test_distance_quantization_hand_checked() -> None:
    pytest.skip("TODO: 使用手算夹具逐弧验证 distance_matrix_int 取整与时间窗边界一致性。")


def test_initial_solution_feasible_and_deterministic() -> None:
    pytest.skip("TODO: 验证最便宜可行插入的确定性、完整覆盖性与无法插完时的显式返回。")


def test_processed_data_matches_dataset_config_no_drift(
    dataset_config_path: Path,
    tmp_path: Path,
) -> None:
    """防漂移门禁：重跑预处理必须生成非空文件，且与入库的 data/processed 逐字节/哈希一致。"""
    _ = (dataset_config_path, tmp_path)
    pytest.skip(
        "TODO: 调用 prepare_dataset(dataset_config_path, output_root=tmp_path)，"
        "断言生成文件列表非空（防止空清单空目录假通过）并逐文件比对哈希。"
    )
