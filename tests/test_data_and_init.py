"""数据加载、量化距离矩阵手算边界、预处理防漂移门禁与初解构造单元测试。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from vrptw.core.data_loader import prepare_dataset
from vrptw.core.distance import compute_distance_matrix_int, quantize_value
from vrptw.core.schema import Customer, Instance, QuantizationSpec
from vrptw.core.validator import validate_routes
from vrptw.solvers.initial_solution import build_cheapest_feasible_insertion


def test_distance_quantization_hand_checked() -> None:
    nodes = tuple(
        Customer(i, i, x, y, 0, 0, 100, 0) for i, (x, y) in enumerate([(0, 0), (1, 1), (3, 4)])
    )
    spec = QuantizationSpec()
    assert compute_distance_matrix_int(nodes, spec) == ((0, 1, 5), (1, 0, 4), (5, 4, 0))
    assert quantize_value(2.5, spec) == 3


def test_initial_solution_feasible_and_deterministic(grouped: Callable[[int], Instance]) -> None:
    instance = grouped(10)
    result = build_cheapest_feasible_insertion(instance)
    assert result == build_cheapest_feasible_insertion(instance)
    assert result.is_complete and not result.unrouted_customers
    assert validate_routes(instance, result.routes, result.objective_int).is_feasible

    limited = build_cheapest_feasible_insertion(
        replace(instance, max_vehicles=1, vehicle_capacity=10)
    )
    assert not limited.is_complete and limited.objective_int is None
    served = set().union(*limited.routes)
    assert limited.unrouted_customers == sorted(set(range(1, 11)) - served)

    failed = build_cheapest_feasible_insertion(replace(instance, max_vehicles=1))
    assert not failed.is_complete and failed.objective_int is None
    assert sorted(failed.routes[0] + failed.unrouted_customers) == list(range(1, 11))


def test_initial_solution_uses_existing_route_before_opening_another() -> None:
    spec = QuantizationSpec()
    nodes = (
        Customer(0, 0, 0, 0, 0, 0, 100, 0),
        Customer(1, 1, 1, 1, 1, 0, 100, 0),
        Customer(2, 2, -1, -1, 1, 0, 100, 0),
    )
    distances = compute_distance_matrix_int(nodes, spec)
    instance = Instance("existing_first", 2, 2, 2, spec, nodes, distances)

    # Rounded arc costs make two single-customer routes cheaper on this fixture.
    initial = build_cheapest_feasible_insertion(instance)
    assert initial.is_complete and initial.routes == [[2, 1]] and initial.objective_int == 5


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
