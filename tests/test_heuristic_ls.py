"""确定性局部搜索单元测试（路线内 2-opt、跨路线 relocate 与 swap）。"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from time import perf_counter

import pytest

from vrptw.core.data_loader import load_processed_instance
from vrptw.core.distance import compute_distance_matrix_int
from vrptw.core.schema import (
    Customer,
    Instance,
    QuantizationSpec,
    StopReason,
    TracePoint,
    freeze_routes,
)
from vrptw.core.validator import validate_routes
from vrptw.solvers.heuristic import greedy_ls, local_search
from vrptw.solvers.heuristic.greedy_ls import HeuristicSolver
from vrptw.solvers.heuristic.local_search import improve_with_local_search
from vrptw.solvers.initial_solution import build_cheapest_feasible_insertion


def _instance(points: list[tuple[int, int]], capacity: int) -> Instance:
    nodes = tuple(
        Customer(i, i, x, y, int(i > 0), 0, 100, 0) for i, (x, y) in enumerate([(0, 0), *points])
    )
    spec = QuantizationSpec()
    return Instance(
        "test",
        len(points),
        len(points),
        capacity,
        spec,
        nodes,
        compute_distance_matrix_int(nodes, spec),
    )


@pytest.mark.parametrize(
    ("op", "points", "capacity", "routes"),
    [
        ("two_opt", [(10, 10), (0, 10), (10, 0)], 3, [[1, 2, 3]]),
        ("relocate", [(10, 0), (11, 0)], 2, [[1], [2]]),
        ("swap", [(-10, 0), (-11, 0), (10, 0), (11, 0)], 2, [[1, 3], [2, 4]]),
    ],
)
def test_local_search_improves_or_preserves_feasibility(
    op: str,
    points: list[tuple[int, int]],
    capacity: int,
    routes: list[list[int]],
) -> None:
    instance = _instance(points, capacity)
    original = freeze_routes(routes)
    initial = validate_routes(instance, routes)
    improved, cost, iterations = improve_with_local_search(instance, routes, 1, [op])
    assert initial.is_feasible and initial.recomputed_objective_int is not None
    assert cost < initial.recomputed_objective_int and iterations > 0
    assert validate_routes(instance, improved, cost).is_feasible
    assert freeze_routes(routes) == original
    if op == "relocate":
        assert len(improved) == 1


def test_local_search_deterministic_tie_breaking() -> None:
    instance = _instance([(10, 0), (10, 0)], 2)
    routes = [[1], [2]]
    results = [improve_with_local_search(instance, routes, 1, ["relocate"]) for _ in range(5)]
    assert results == [([[1, 2]], 20, 1)] * 5


def test_heuristic_records_initial_stage_snapshot(grouped: Callable[[int], Instance]) -> None:
    instance = grouped(10)
    initial = build_cheapest_feasible_insertion(instance)
    trace = []
    solver = HeuristicSolver()
    result = solver.solve(instance, 1, 42, {}, trace.append)
    snapshot = result.stage_snapshots["initial"]
    assert snapshot.routes == trace[0].routes == freeze_routes(initial.routes)
    assert snapshot.objective_int == trace[0].objective_int == initial.objective_int
    assert snapshot.elapsed_sec <= result.solve_time_sec
    assert (
        result.routes is not None
        and validate_routes(
            instance,
            result.routes,
            result.objective_int,
        ).is_feasible
    )
    result.routes[0].clear()
    assert snapshot.routes == freeze_routes(initial.routes)
    timed_out = solver.solve(instance, 0, 42, {})
    assert timed_out.stop_reason == StopReason.TIME_LIMIT and timed_out.routes is None


@pytest.fixture
def improving_instance(repo_root: Path) -> Instance:
    path = repo_root / "data/processed/test/n10/R1G3TEST010002A01.json"
    return load_processed_instance(path)


@pytest.mark.parametrize(
    ("limits", "expected"),
    [
        ({"max_iterations": 0}, 0),
        ({"max_iterations": 1}, 1),
        ({"max_iterations": 0, "max_moves": 1}, 0),
        ({"max_iterations": 2, "max_moves": 1}, 1),
        ({"max_iterations": None, "max_moves": 0}, 0),
    ],
)
def test_heuristic_iteration_budget(
    improving_instance: Instance, limits: dict[str, int | None], expected: int
) -> None:
    trace = []
    result = HeuristicSolver().solve(improving_instance, 60, 42, limits, trace.append)
    assert result.stop_reason == StopReason.ITER_LIMIT
    assert result.iterations == expected
    assert [point.iteration for point in trace] == list(range(expected + 1))


def test_heuristic_deadline_takes_precedence(
    improving_instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    start = now = perf_counter()
    monkeypatch.setattr(greedy_ls, "perf_counter", lambda: now)
    monkeypatch.setattr(local_search, "perf_counter", lambda: now)

    def on_trace(point: TracePoint) -> None:
        nonlocal now
        assert point.iteration == 0
        now = start + 60

    result = HeuristicSolver().solve(
        improving_instance, 60, 42, {"max_iterations": 0}, on_trace, start
    )
    assert result.stop_reason == StopReason.TIME_LIMIT
    assert result.iterations == 0 and result.routes


def test_heuristic_rejects_empty_instance() -> None:
    with pytest.raises(ValueError, match="at least one customer"):
        HeuristicSolver().solve(_instance([], 1), 1, 42, {})
