"""公共距离与时间量化计算模块。

所有算法、现有 10 客户 DP 及独立校验器必须共用此处的缩放与取整规则，
避免因浮点截断差异导致时间窗可行性或最优路径不一致。
"""

from __future__ import annotations

from vrptw.core.schema import Customer, QuantizationSpec


def quantize_value(value: float, spec: QuantizationSpec) -> int:
    """按全局 QuantizationSpec 将非负浮点值量化为整数。"""
    raise NotImplementedError(
        "TODO: 实现 round_half_up / truncate / round / floor 量化逻辑。"
    )


def dequantize_value(value_int: int, spec: QuantizationSpec) -> float:
    """将量化整数目标值还原为浮点展示值。"""
    return value_int / spec.scale_factor


def compute_distance_matrix_int(
    nodes: tuple[Customer, ...],
    spec: QuantizationSpec,
) -> tuple[tuple[int, ...], ...]:
    """计算 (n+1) x (n+1) 的量化整数欧氏距离矩阵（对角线严格为 0）。"""
    raise NotImplementedError("TODO: 实现统一欧氏距离矩阵计算与整数化。")
