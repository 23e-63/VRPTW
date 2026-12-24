"""LNS regressions for the destroy, insert and solve contracts."""

from __future__ import annotations

import random
from dataclasses import replace
from itertools import count

import pytest

from vrptw.core.distance import compute_distance_matrix_int
from vrptw.core.schema import Customer, Instance, QuantizationSpec, SolveStatus, StopReason
from vrptw.core.validator import validate_routes
from vrptw.solvers import _insertion, initial_solution
from vrptw.solvers.initial_solution import build_cheapest_feasible_insertion
from vrptw.solvers.lns import lns_solver
from vrptw.solvers.lns.destroy import related_customer_orders, remove_high_distance, remove_related
from vrptw.solvers.lns.lns_solver import LNSSolver
from vrptw.solvers.lns.repair import repair_most_constrained_first


class TopRank(random.Random):
    def random(self) -> float:
        return 0.0


def test_distance_removal_recalculates_neighbor_contributions() -> None:
    spec = QuantizationSpec()
    nodes = tuple(Customer(i, i, x, 0, 1, 0, 50, 0) for i, x in enumerate((0, -5, -1, -3, 2)))
    instance = Instance("line", 4, 1, 4, spec, nodes, compute_distance_matrix_int(nodes, spec))
    # First remove 1 (saving 8). This exposes 3 (saving 4) before 4 (saving 4).
    # Customer 2 had saving 4 in the original route but now lies on the direct arc.
    routes = [[1, 2, 3, 4]]
    remaining, removed = remove_high_distance(instance, routes, 2, TopRank())
    assert removed == [1, 3]
    assert remaining == [[2, 4]]
    assert routes == [[1, 2, 3, 4]]


def test_relatedness_combines_distance_and_window_midpoint() -> None:
    spec = QuantizationSpec()
    nodes = tuple(
        Customer(i, i, x, 0, 1, ready, ready + 20, 0)
        for i, (x, ready) in enumerate(((0, 100), (1, 10), (2, 30), (3, 10)))
    )
    instance = Instance("related", 3, 1, 3, spec, nodes, compute_distance_matrix_int(nodes, spec))
    ranks = related_customer_orders(instance)
    assert ranks[1] == (3, 2)
    remaining, removed = remove_related([[1, 2, 3]], 2, TopRank(), ranks)
    assert removed == [1, 3]
    assert remaining == [[2]]


def test_repair_respects_closed_windows_and_rolls_back_when_insertion_is_impossible() -> None:
    spec = QuantizationSpec()
    nodes = (
        Customer(0, 0, 0, 0, 0, 0, 10, 0),
        Customer(1, 1, 2, 0, 1, 2, 2, 2),
        Customer(2, 2, 5, 0, 1, 7, 7, 0),
    )
    inst = Instance("closed", 2, 1, 2, spec, nodes, compute_distance_matrix_int(nodes, spec))
    partial = [[1]]
    assert repair_most_constrained_first(inst, partial, [2]) == (False, partial, None)
    assert partial == [[1]]

    inst = replace(inst, nodes=(replace(nodes[0], due_date_int=12), *nodes[1:]))
    ok, routes, objective = repair_most_constrained_first(inst, partial, [2])
    assert ok and routes == [[1, 2]] and objective == 10
    assert validate_routes(inst, routes, objective).is_feasible


@pytest.mark.parametrize(
    ("mode", "counts"),
    [
        ("alternating", {"random": 3, "high_distance": 2, "related": 0}),
        ("random", {"random": 5, "high_distance": 0, "related": 0}),
        ("high_distance", {"random": 0, "high_distance": 5, "related": 0}),
        ("related", {"random": 0, "high_distance": 0, "related": 5}),
    ],
)
def test_each_mode_and_iteration_limit_publish_auditable_routes(grouped, mode, counts) -> None:
    instance = grouped(25)
    initial = build_cheapest_feasible_insertion(instance)
    events = []
    result = LNSSolver().solve(
        instance,
        5,
        142,
        {
            "destroy_mode": mode,
            "remove_ratio": 0.3,
            "max_iterations": 5,
        },
        events.append,
    )
    assert result.status == SolveStatus.FEASIBLE
    assert result.stop_reason == StopReason.ITER_LIMIT
    assert result.iterations == 5
    assert result.metadata["operator_counts"] == counts
    assert result.metadata["remove_count"] == 7
    assert result.stage_snapshots["initial"].routes == tuple(map(tuple, initial.routes))
    assert validate_routes(instance, result.routes, result.objective_int).objective_matches_reported
    assert [event.event for event in events][:: len(events) - 1] == ["first_feasible", "final"]
    assert all(validate_routes(instance, e.routes, e.objective_int).is_feasible for e in events)
    assert result.metadata["time_to_best_sec"] == next(
        e.elapsed_sec for e in events if e.objective_int == result.objective_int
    )


def test_zero_time_budget_returns_unknown_without_attempt(grouped) -> None:
    result = LNSSolver().solve(grouped(10), 0, 142, {"max_iterations": 500})
    assert result.status == SolveStatus.UNKNOWN
    assert result.stop_reason == StopReason.TIME_LIMIT
    assert result.iterations == 0 and result.routes is None


def test_shared_initialization_timeout(grouped, monkeypatch) -> None:
    clock = count()
    for module in (_insertion, initial_solution, lns_solver):
        monkeypatch.setattr(module, "perf_counter", clock.__next__)

    result = LNSSolver().solve(grouped(10), 5, 142, {}, start_time=0)

    assert result.status == SolveStatus.UNKNOWN and result.stop_reason == StopReason.TIME_LIMIT
    assert result.iterations == 0 and result.routes is None
    assert result.metadata["unrouted_customers"]


def test_failed_shared_initialization_before_deadline_is_init_failed(grouped, monkeypatch) -> None:
    for module in (_insertion, initial_solution, lns_solver):
        monkeypatch.setattr(module, "perf_counter", lambda: 0.0)
    instance = replace(grouped(10), max_vehicles=1, vehicle_capacity=1)

    result = LNSSolver().solve(instance, 5, 142, {}, start_time=0)

    assert result.status == SolveStatus.UNKNOWN and result.stop_reason == StopReason.INIT_FAILED
    assert result.iterations == 0 and result.routes is None
    assert result.metadata["unrouted_customers"]
