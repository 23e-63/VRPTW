"""Hand-computed routes and run records, independent of all solver code."""

from dataclasses import asdict, replace
from typing import Any

import pytest

from vrptw.core.route_audit import audit_pair, audit_routes, audit_run
from vrptw.core.schema import (
    Customer,
    Instance,
    QuantizationSpec,
    SolveResult,
    SolveStatus,
    StopReason,
)

# Arc rounding gives 1 + 1 < 3. Departure at 2, service at 7 and 10, return at 15.
CASE = Instance(
    "HAND",
    2,
    2,
    5,
    QuantizationSpec(),
    (
        Customer(0, 0, 0, 0, 0, 2, 15, 0),
        Customer(1, 7, 1, 1, 2, 7, 7, 2),
        Customer(2, 9, 2, 2, 3, 10, 10, 2),
    ),
    ((0, 1, 3), (1, 0, 1), (3, 1, 0)),
)


def record(cost: int | None = 5, bound: int | None = 4, *, proven: bool = False) -> dict[str, Any]:
    status = SolveStatus.FEASIBLE if cost is not None else SolveStatus.UNKNOWN
    reason = StopReason.TIME_LIMIT
    if proven:
        if cost is None:
            status, reason = SolveStatus.INFEASIBLE, StopReason.PROVEN_INFEASIBLE
        else:
            status, reason = SolveStatus.OPTIMAL, StopReason.PROVEN_OPTIMAL
    routes = None if cost is None else ([[1], [2]] if cost == 8 else [[1, 2]])
    return asdict(
        SolveResult(
            "hand",
            "example",
            status,
            reason,
            routes,
            cost,
            float(cost) if cost is not None else None,
            len(routes) if routes else None,
            0.25,
            bound,
            float(bound) if bound is not None else None,
        )
    )


def test_route_replay() -> None:
    result = audit_routes(CASE, ((1, 2),), 5)
    assert result["objective_int"] == 5
    assert result["num_vehicles"] == 1
    (route,) = result["routes"]
    assert route["customers"] == [1, 2]
    assert route["arrivals"] == [3, 10]
    assert route["waits"] == [4, 0]
    assert route["service_starts"] == [7, 10]
    assert route["loads"] == [2, 5]
    assert (route["distance"], route["load"], route["return_time"]) == (5, 5, 15)


def test_half_up_and_display_scale() -> None:
    case = replace(
        CASE,
        scale=1,
        quantization=QuantizationSpec(scale_factor=2),
        nodes=(CASE.depot, replace(CASE.nodes[1], x=0.25, y=0)),
        distance_matrix_int=((0, 1), (1, 0)),
    )
    row = dict(
        record(), routes=[[1]], objective_int=2, total_distance=1, best_bound_int=2, best_bound=1
    )
    assert audit_run(case, row)["objective_int"] == 2
    with pytest.raises(ValueError):
        audit_run(case, dict(row, total_distance=2))


@pytest.mark.parametrize(
    ("routes", "cost"),
    [
        (None, 5),
        ([], 0),
        ([[], [1, 2]], 5),
        ([[1]], 2),
        ([[1], [1, 2]], 7),
        ([[0, 1, 2]], 5),
        ([[1, -1]], 5),
        ([[1, 3]], 5),
        ([bytes([1, 2])], 5),
        ([[True, 2]], 5),
        ([[1.0, 2]], 5),
        ([[1, 2]], 5.0),
        ([[1, 2]], 6),
        ([[2, 1]], 5),
    ],
)
def test_invalid_route(routes: Any, cost: Any) -> None:
    with pytest.raises(ValueError):
        audit_routes(CASE, routes, cost)


def test_capacity_fleet_and_depot_deadline() -> None:
    with pytest.raises(ValueError, match="capacity"):
        audit_routes(replace(CASE, vehicle_capacity=4), [[1, 2]], 5)
    with pytest.raises(ValueError, match="vehicle"):
        audit_routes(replace(CASE, max_vehicles=1), [[1], [2]], 8)
    late = (replace(CASE.depot, due_date_int=14), *CASE.nodes[1:])
    with pytest.raises(ValueError, match="return"):
        audit_routes(replace(CASE, nodes=late), [[1, 2]], 5)


def test_unused_arc_corruption_detected_even_without_a_solution() -> None:
    for row in ((0, 1, 4), (0, True, 3), (0, 1)):
        case = replace(CASE, distance_matrix_int=(row, *CASE.distance_matrix_int[1:]))
        with pytest.raises(ValueError, match="matrix"):
            audit_routes(case, [[1, 2]], 5)
        with pytest.raises(ValueError, match="matrix"):
            audit_run(case, record(None))


@pytest.mark.parametrize(
    "case",
    [
        replace(CASE, quantization=QuantizationSpec(rounding_mode="floor")),
        replace(CASE, quantization=QuantizationSpec(travel_time_equals_distance=False)),
        replace(CASE, quantization=QuantizationSpec(scale_factor=0)),
        replace(CASE, nodes=(replace(CASE.depot, x=float("inf")), *CASE.nodes[1:])),
        replace(CASE, nodes=(replace(CASE.depot, index=1), *CASE.nodes[1:])),
        replace(CASE, nodes=(replace(CASE.depot, service_time_int=1), *CASE.nodes[1:])),
        replace(CASE, vehicle_capacity=0),
    ],
)
def test_bad_numerical_contract(case: Instance) -> None:
    with pytest.raises(ValueError):
        audit_run(case, record(None))


@pytest.mark.parametrize(
    "change",
    [
        {"objective_int": None},
        {"total_distance": 5.1},
        {"num_vehicles": True},
        {"num_vehicles": 2},
        {"solve_time_sec": float("nan")},
        {"solve_time_sec": float("inf")},
        {"solve_time_sec": -0.01},
        {"solve_time_sec": False},
        {"status": "OPTIMAL"},
        {"status": "OPTIMAL", "stop_reason": "PROVEN_OPTIMAL"},
        {"status": "UNKNOWN"},
        {"status": "BAD"},
        {"stop_reason": "PROVEN_INFEASIBLE"},
        {"stop_reason": "ERROR"},
        {"best_bound_int": 6, "best_bound": 6.0},
        {"best_bound_int": 4.0},
        {"best_bound_int": 10**500},
        {"best_bound": None},
        {"best_bound": float("inf")},
        {"best_bound": 3.9},
        {"routes": None},
    ],
)
def test_inconsistent_run(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        audit_run(CASE, {**record(), **change})


def test_missing_fields_and_absent_proof() -> None:
    incomplete = record(None)
    del incomplete["routes"]
    with pytest.raises(ValueError):
        audit_run(CASE, incomplete)
    with pytest.raises(ValueError):
        audit_run(CASE, record(5, None, proven=True))
    with pytest.raises(ValueError):
        audit_run(CASE, dict(record(None), num_vehicles=0))
    with pytest.raises(ValueError):
        audit_run(CASE, record(None, 4, proven=True))


def test_proof_classification_and_gap() -> None:
    cert = record(5, 5, proven=True)
    dual = audit_pair(CASE, cert, dict(cert, status="OPTIMAL", stop_reason="PROVEN_OPTIMAL"))
    assert (dual["proof"], dual["lower"], dual["upper"], dual["gap"]) == ("dual", 5, 5, 0)
    single = audit_pair(CASE, record(8), cert)
    assert single["proof"] == "single"
    assert single["comparison"] == "different_feasible" and single["timeouts"] == ["left"]
    assert single["bound_closed"] and single["upper"] == 5
    diff = audit_pair(CASE, record(), record(8))
    assert (diff["proof"], diff["structural"], diff["lower"], diff["upper"]) == ("none", 3, 4, 5)
    assert diff["gap"] == pytest.approx(0.2)
    assert diff["category"] != audit_pair(CASE, record(), record())["category"]
    closed = audit_pair(CASE, record(), record(None, 5))
    assert closed["proof"] == "none" and closed["bound_closed"]


def test_incomplete_and_reference_bounds() -> None:
    no_solution = record(None, None)
    partial = audit_pair(CASE, no_solution, no_solution)
    assert partial["lower"] == 3
    assert partial["upper"] is None and partial["gap"] is None
    assert partial["timeouts"] == ["left", "right"]
    assert partial["comparison"] == "no_solution"
    by_reference = audit_pair(CASE, no_solution, record(8), reference=5)
    assert by_reference["upper"] == 5 and by_reference["lower"] == 4
    assert by_reference["proof"] == "none"
    split = audit_pair(replace(CASE, vehicle_capacity=3), record(8), no_solution)
    assert split["structural"] == 4
    weak = audit_pair(CASE, record(None, -1), record(8, None))
    assert weak["lower"] == 3 and weak["comparison"] == "right_only"


def test_zero_cost_and_gap() -> None:
    case = replace(
        CASE,
        nodes=tuple(replace(node, x=0, y=0) for node in CASE.nodes),
        distance_matrix_int=((0, 0, 0),) * 3,
    )
    result = audit_pair(case, record(0, 0), record(None, None))
    assert result["gap"] == 0 and result["bound_closed"]


def test_cross_run_conflicts() -> None:
    infeasible = record(None, None, proven=True)
    assert audit_run(CASE, infeasible)["status"] == "INFEASIBLE"
    with pytest.raises(ValueError):
        audit_pair(CASE, infeasible, record(None))
    with pytest.raises(ValueError):
        audit_pair(CASE, record(5), record(None, 6))
    with pytest.raises(ValueError):
        audit_pair(CASE, record(5, 5, proven=True), record(8, 8, proven=True))
    with pytest.raises(ValueError):
        audit_pair(CASE, record(5, 5, proven=True), record(8), reference=4)
    with pytest.raises(ValueError):
        audit_pair(CASE, record(None, None), record(None, None), reference=2)
    with pytest.raises(ValueError):
        audit_pair(CASE, record(), record(), reference=True)
