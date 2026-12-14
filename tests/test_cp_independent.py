"""Independent verifier checks using freshly constructed instances and exhaustive oracles."""

import json
import math
import random
from dataclasses import asdict, replace
from itertools import permutations

import pytest

from vrptw.core.schema import Customer, Instance, QuantizationSpec, SolveStatus, StopReason
from vrptw.core.validator import validate_routes
from vrptw.solvers.exact import cp_sat


def make_case(customers, vehicles, capacity, horizon, *, departure=0, scale=1):
    nodes = (Customer(0, 0, 0, 0, 0, departure, horizon, 0),) + tuple(
        Customer(i, i, *args) for i, args in enumerate(customers, 1)
    )
    matrix = tuple(
        tuple(math.floor(scale * math.hypot(a.x - b.x, a.y - b.y) + 0.5) for b in nodes)
        for a in nodes
    )
    return Instance(
        "synthetic", len(customers), vehicles, capacity, QuantizationSpec(scale), nodes, matrix
    )


@pytest.fixture
def solver():
    s = cp_sat.CPSATSolver()
    s.prepare(None)
    return s


@pytest.mark.parametrize(
    "config",
    [
        {"num_search_workers": 2},
        {"num_workers": 0},
        {"num_search_workers": 1.5},
        {"relative_gap_limit": 0.001},
        {"absolute_gap_limit": 0.1},
        {"routing_hint_seconds": -1},
        {"deadline_margin_sec": math.nan},
    ],
)
def test_invalid_configuration_rejected(solver, grouped, config):
    with pytest.raises(ValueError):
        solver.solve(grouped(4), 1, 42, config)


def test_matrix_is_checked_against_coordinates(solver):
    inst = make_case([(0.25, 0, 1, 0, 10, 0), (0.75, 0, 2, 0, 10, 0)], 2, 3, 10, scale=2)
    good = solver.solve(inst, 2, 42, {})
    assert good.objective_int == good.best_bound_int == 4
    assert good.total_distance == 2
    broken = [list(row) for row in inst.distance_matrix_int]
    broken[1][2] += 1
    with pytest.raises(ValueError, match="distance"):
        solver.solve(replace(inst, distance_matrix_int=tuple(map(tuple, broken))), 2, 42, {})


def test_unsafe_objective_range_is_rejected_before_native_search(solver):
    inst = make_case([(2**52, 0, 1, 0, 2**54, 0)], 1, 1, 2**54)
    with pytest.raises(ValueError, match="binary64"):
        solver.solve(inst, 2, 42, {})


@pytest.mark.parametrize("enhanced", [True, False])
@pytest.mark.parametrize("outbound", [True, False])
def test_nonmetric_rounded_arcs_and_zero_service(solver, enhanced, outbound):
    # D -> B costs 3 but D -> A -> B costs 2. A direct-trip reachability test
    # incorrectly eliminates B at its deadline. Only one customer order works.
    customers = (
        [(1, 1, 1, 1, 1, 0), (2, 2, 1, 2, 2, 0)]
        if outbound
        else [(2, 2, 1, 3, 3, 0), (1, 1, 1, 4, 4, 0)]
    )
    inst = make_case(customers, 1, 2, 5)
    result = solver.solve(inst, 2, 12, {"enhanced": enhanced})
    assert result.status == SolveStatus.OPTIMAL
    assert result.routes == [[1, 2]]
    assert result.objective_int == result.best_bound_int == 5
    assert result.metadata["native_status"] == "OPTIMAL"


def test_closed_windows_wait_service_and_return(solver):
    inst = make_case([(3, 0, 2, 10, 10, 4), (5, 0, 2, 16, 16, 2)], 1, 4, 23, departure=4)
    result = solver.solve(inst, 2, 12, {})
    assert result.status == SolveStatus.OPTIMAL and result.routes == [[1, 2]]
    assert result.objective_int == result.best_bound_int == 10
    for node, change in [(0, {"due_date_int": 22}), (1, {"service_time_int": 5})]:
        nodes = list(inst.nodes)
        nodes[node] = replace(nodes[node], **change)
        infeasible = solver.solve(replace(inst, nodes=tuple(nodes)), 2, 12, {})
        assert infeasible.status == SolveStatus.INFEASIBLE
        assert infeasible.routes is infeasible.best_bound_int is None


def test_callback_records_first_solution_and_independent_bound(solver, grouped):
    inst = grouped(10)
    events = []
    result = solver.solve(inst, 3, 42, {}, events.append)
    assert result.status == SolveStatus.OPTIMAL
    assert result.objective_int == result.best_bound_int == 480
    assert events and events[0].event == "first_feasible"
    assert all(x.event == "improvement" for x in events[1:])
    assert all(validate_routes(inst, x.routes, x.objective_int).is_feasible for x in events)
    assert all(0 <= x.elapsed_sec < 3 for x in events)
    assert all(
        a.elapsed_sec <= b.elapsed_sec and a.objective_int > b.objective_int
        for a, b in zip(events, events[1:], strict=False)
    )
    assert events[-1].objective_int == result.objective_int
    meta = result.metadata
    assert meta["first_feasible_sec"] == events[0].elapsed_sec
    assert meta["improvements"] == len(events) - 1
    assert meta["hint_distance"] == 480
    assert meta["assignment_bound"] <= 480
    assert meta["bound_source"] == "cp_sat_optimal"
    assert meta["bound_elapsed_sec"] < 3 and meta["overrun_sec"] == 0
    assert meta["routing_parameters"]["num_workers"] == 1
    assert meta["native_in_time"] and "status: OPTIMAL" in meta["native_response_stats"]
    assert "num_workers: 1" in meta["native_parameters"]
    assert meta["config"]["num_search_workers"] == 1
    assert meta["config"]["absolute_gap_limit"] == meta["config"]["relative_gap_limit"] == 0
    json.dumps(asdict(result), allow_nan=False)


def test_subset_builder_and_extractor_keep_original_indices(grouped):
    from ortools.sat.python import cp_model

    inst = grouped(8)
    m, x, _, _ = cp_sat.model_for(inst, [8, 5, 7], 1)
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    assert solver.solve(m) == cp_model.OPTIMAL
    routes = cp_sat.extract(x, solver)
    assert len(routes) == 1 and sorted(routes[0]) == [5, 7, 8]
    assert solver.objective_value == 160


def test_zero_time_zero_distance_and_no_subtours(solver):
    inst = make_case([(0, 0, 0, 0, 0, 0)] * 4, 1, 1, 0)
    r = solver.solve(inst, 2, 42, {})
    assert r.status == SolveStatus.OPTIMAL and r.objective_int == r.best_bound_int == 0
    assert r.num_vehicles == 1 and sorted(r.routes[0]) == [1, 2, 3, 4]
    assert r.metadata["assignment_bound"] == 0


def test_assignment_does_not_use_depot_slots_as_customer_self_loops(solver):
    # All visits are simultaneous at different sites. Each must have its own
    # vehicle, even though capacity alone would suggest just one.
    customers = [(i, 0, 1, 8, 8, 1) for i in range(1, 5)]
    inst = make_case(customers, 4, 10, 20)
    r = solver.solve(inst, 2, 42, {})
    assert r.status == SolveStatus.OPTIMAL
    assert r.num_vehicles == r.metadata["vehicle_lower_bound"] == 4
    assert r.objective_int == r.best_bound_int == r.metadata["assignment_bound"] == 20
    impossible = solver.solve(replace(inst, max_vehicles=3), 2, 42, {})
    assert impossible.status == SolveStatus.INFEASIBLE
    assert impossible.objective_int is impossible.routes is None
    native = solver.solve(replace(inst, max_vehicles=3), 2, 42, {"enhanced": False})
    assert native.status == SolveStatus.INFEASIBLE
    assert native.metadata["native_status"] == "INFEASIBLE"
    assert native.metadata["infeasibility_source"] == "cp_sat_response"
    assert native.metadata["routing_status"] == "NOT_RUN"


def test_untimely_updates_cannot_change_the_evidence(grouped, monkeypatch):
    now = 10.0
    monkeypatch.setattr(cp_sat, "perf_counter", lambda: now)
    inst = grouped(4)
    evidence = cp_sat._Run(inst, now, 2, cp_sat._configuration({}, 2, 4), None)
    evidence.record_bound(12.99, "earlier")
    now += 2
    evidence.record_bound(80, "late")
    evidence.offer([[1, 2, 3, 4]], 80, "late")
    result = evidence.finish(SolveStatus.OPTIMAL)
    assert result.status == SolveStatus.UNKNOWN and result.stop_reason == StopReason.TIME_LIMIT
    assert result.objective_int is result.routes is None
    assert result.best_bound_int == 12 and result.metadata["bound_source"] == "earlier"


@pytest.mark.parametrize("enhanced", [True, False])
def test_proof_returning_after_deadline_is_discarded(solver, grouped, monkeypatch, enhanced):
    # Only the wall clock is controlled. Both native solvers run normally.
    now = 100.0
    monkeypatch.setattr(cp_sat, "perf_counter", lambda: now)
    events = []

    def expire(event):
        nonlocal now
        events.append(event)
        now = 104.0

    inst = grouped(4)
    result = solver.solve(inst, 3, 42, {"enhanced": enhanced}, expire)
    assert result.status == SolveStatus.FEASIBLE
    assert result.stop_reason == StopReason.TIME_LIMIT
    assert len(events) == 1 and result.objective_int == events[0].objective_int == 80
    assert result.best_bound_int is None or result.best_bound_int <= result.objective_int
    assert not result.metadata["native_in_time"]
    assert validate_routes(inst, result.routes, result.objective_int).is_feasible


def brute_force(inst):
    best = math.inf
    n = inst.num_customers
    for order in permutations(range(1, n + 1)):
        for mask in range(1 << (n - 1)):
            if mask.bit_count() >= inst.max_vehicles:
                continue
            cuts = [0, *(i + 1 for i in range(n - 1) if mask & (1 << i)), n]
            routes = [order[i:j] for i, j in zip(cuts, cuts[1:], strict=False)]
            report = validate_routes(inst, routes)
            if report.is_feasible:
                best = min(best, report.recomputed_objective_int)
    return None if best == math.inf else best


def test_enhancements_preserve_exhaustive_optima(solver):
    rng = random.Random(972)
    outcomes = set()
    for case in range(12):
        customers = []
        for _ in range(5):
            x, y = rng.randint(-4, 6), rng.randint(-4, 6)
            start = rng.randint(0, 12)
            customers.append(
                (x, y, rng.randint(1, 4), start, start + rng.randint(4, 20), rng.randrange(4))
            )
        for order in (customers, list(reversed(customers))):
            inst = make_case(order, 1 + case % 3, 8, 25)
            expected = brute_force(inst)
            for enhanced in (False, True):
                result = solver.solve(inst, 2, 42, {"enhanced": enhanced})
                outcomes.add(result.status)
                if expected is None:
                    assert result.status == SolveStatus.INFEASIBLE
                    assert result.objective_int is result.best_bound_int is None
                else:
                    assert result.status == SolveStatus.OPTIMAL
                    assert result.objective_int == result.best_bound_int == expected
                    assert validate_routes(inst, result.routes, expected).is_feasible
                    if enhanced:
                        meta = result.metadata
                        bounds = meta["assignment_bounds"]
                        assert set(bounds) == {"distance", "load_5", "load_8", "time_1", "time_2"}
                        assert all(type(v) is int and v <= expected for v in bounds.values())
                        assert max(bounds.values()) == meta["assignment_bound"] <= expected
    assert outcomes == {SolveStatus.INFEASIBLE, SolveStatus.OPTIMAL}
