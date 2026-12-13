"""n=10 紧时间窗多车精确解一致性测试（与 CLI 共用 experiment.exact_verification）。"""

from __future__ import annotations

import pytest

from vrptw.core.schema import Customer, Instance, QuantizationSpec
from vrptw.experiment.exact_verification import verify_cpsat_vs_dp10
from vrptw.solvers.exact.dp_10 import MAX_DP_CUSTOMERS, solve_dp_10


def test_dp_10_rejects_instances_larger_than_10() -> None:
    """显式门禁：solve_dp_10 对 n > 10 实例应立即抛 ValueError。"""
    nodes = tuple(
        Customer(
            index=i,
            raw_id=i,
            x=float(i),
            y=0.0,
            demand=0 if i == 0 else 1,
            ready_time_int=0,
            due_date_int=1000,
            service_time_int=0,
        )
        for i in range(MAX_DP_CUSTOMERS + 2)
    )
    zeros = tuple(tuple(0 for _ in nodes) for _ in nodes)
    oversized = Instance(
        instance_id="oversized_11",
        scale=11,
        max_vehicles=5,
        vehicle_capacity=100,
        quantization=QuantizationSpec(),
        nodes=nodes,
        distance_matrix_int=zeros,
    )
    with pytest.raises(ValueError, match="n <= 10"):
        solve_dp_10(oversized)


def test_cpsat_matches_dp_on_n10_multi_vehicle_fixture() -> None:
    nodes = tuple(Customer(i, i, i, 0, int(i > 0), i, i if i else 20, 0) for i in range(11))
    dist = tuple(tuple(abs(i - j) for j in range(11)) for i in range(11))
    inst = Instance("two", 10, 2, 5, QuantizationSpec(), nodes, dist)
    result = verify_cpsat_vs_dp10(inst)
    assert result.passed
    assert result.dp_vehicles == result.cpsat_vehicles == 2
    assert result.dp_objective_int == 30
