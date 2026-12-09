"""公共数据读取、预处理与按 dataset.yaml 切片加载模块。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from vrptw.core.schema import Instance, QuantizationSpec


def load_dataset_config(dataset_config_path: str | Path) -> dict[str, Any]:
    """读取 data/dataset.yaml 数据集定义清单。"""
    raise NotImplementedError("TODO: 实现 dataset.yaml 读取与字段校验。")


def load_raw_instance(
    raw_path: str | Path,
    quantization: QuantizationSpec,
    customer_ids: list[int] | None = None,
) -> Instance:
    """从原始算例文件读取并按指定客户子集与量化规则构造 Instance。"""
    raise NotImplementedError("TODO: 实现原始算例解析、客户切片与距离矩阵生成。")


def save_processed_instance(instance: Instance, output_path: str | Path) -> None:
    """将预处理后的标准化 Instance 落盘到 data/processed/<nK>/。"""
    raise NotImplementedError("TODO: 实现预处理算例序列化保存。")


def load_processed_instance(processed_path: str | Path) -> Instance:
    """从 data/processed/<nK>/ 加载标准化只读 Instance。"""
    raise NotImplementedError("TODO: 实现预处理算例反序列化读取。")


def prepare_dataset(
    dataset_config_path: str | Path,
    output_root: str | Path | None = None,
) -> list[Path]:
    """依据 dataset.yaml 核对原始文件 sha256 并生成四档预处理算例文件。

    Args:
        dataset_config_path: data/dataset.yaml 路径。
        output_root: 可选覆盖输出根目录（便于单测在 tmp_path 中执行防漂移比对）。

    Returns:
        生成的标准化算例文件路径列表。
    """
    raise NotImplementedError("TODO: 实现数据集一键预处理流水线。")
