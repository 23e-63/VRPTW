"""独立路线校验器负向测试与高危边界测试。

优先覆盖：
- 必须出两辆车的紧时间窗/容量场景；
- 等待后恰好卡时间窗端点（ready_time / due_date）开始服务；
- 服务完成后回仓超时；
- 客户重复访问、漏访、包含空路线、超过最大车辆数；
- 求解器自报目标与独立重算目标不一致。
"""

from __future__ import annotations

import pytest


def test_validator_rejects_violations() -> None:
    pytest.skip(
        "TODO: 构造超载、超时窗、回仓超时、漏客、重客、空路线、超车数与目标不符等负向用例。"
    )


def test_validator_accepts_tight_boundary_route() -> None:
    pytest.skip("TODO: 验证等待后恰好卡端点开始服务并准时回仓的边界合法解。")
