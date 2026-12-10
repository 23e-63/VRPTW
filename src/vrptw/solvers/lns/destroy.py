"""[@Tr1kz7 负责] LNS 破坏算子（随机移除 & 高距离贡献移除，每轮移除约 10% 客户）。"""

from __future__ import annotations

import random

from vrptw.core.schema import Instance, Route


def remove_random(
    routes: list[Route],
    num_remove: int,
    rng: random.Random,
) -> tuple[list[Route], list[int]]:
    """随机移除 num_remove 个客户，返回 (部分解路线, 被移除客户列表)。"""
    raise NotImplementedError("TODO [@Tr1kz7]: 实现随机移除算子。")


def remove_high_distance(
    instance: Instance,
    routes: list[Route],
    num_remove: int,
    rng: random.Random,
) -> tuple[list[Route], list[int]]:
    """移除高距离贡献的 num_remove 个客户（固定平局规则），返回 (部分解路线, 被移除客户列表)。"""
    raise NotImplementedError("TODO [@Tr1kz7]: 实现高距离贡献移除算子。")
