"""大邻域搜索（LNS）破坏/修复算子与对照模式单元测试。"""

from __future__ import annotations

import pytest


def test_destroy_removal_count_and_alternating_vs_random_modes() -> None:
    pytest.skip(
        "TODO: 验证移除数量符合 max(1, n // 10)，且 alternating 交替调用随机/高距离移除、"
        "random 仅用随机移除。"
    )


def test_repair_most_constrained_first_and_rollback_on_failure() -> None:
    pytest.skip("TODO: 验证可行插入位置最少客户优先插回及修复失败时安全回退到破坏前可行解。")
