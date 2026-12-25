"""Independent small examples for construction, stopping and reinforcement."""

from dataclasses import asdict

import pytest

from vrptw.core.schema import Customer, Instance, QuantizationSpec, SolveStatus, StopReason
from vrptw.core.validator import validate_routes
from vrptw.experiment import runner
from vrptw.experiment.aco_trace import validate_traces
from vrptw.solvers.aco import ACOSolver, PheromoneTable
from vrptw.solvers.aco.config import ACOConfig
from vrptw.solvers.aco.strategies import reinforce


def example(max_vehicles=2, deadline=9, demand=2):
    return Instance(
        "TEST",
        2,
        max_vehicles,
        2,
        QuantizationSpec(),
        (
            Customer(0, 0, 0, 0, 0, 0, deadline, 0),
            Customer(1, 1, 2, 0, demand, 6, 6, 1),
            Customer(2, 2, 2, 0, demand, 2, 5, 1),
        ),
        ((0, 2, 2), (2, 0, 0), (2, 0, 0)),
    )


def test_fixed_uniform_pheromone_never_mutates_table():
    table = PheromoneTable(3, update_enabled=False)
    table.update([[1, 2]], 4)
    assert all(table.get(i, j) == 1 for i in range(3) for j in range(3))


def test_pheromone_evaporation_and_best_route_reinforcement():
    table = PheromoneTable(3)
    table.update([[1, 2]], 4)
    assert [table.get(i, j) for i, j in [(0, 1), (1, 2), (2, 0), (0, 2)]] == [1.05] * 3 + [0.8]


@pytest.mark.parametrize("strategy", ["ib_aco", "gb_aco", "mmas"])
def test_reinforcement(strategy):
    table = PheromoneTable(3)
    cfg = ACOConfig(strategy=strategy)
    for _ in range(80):
        reinforce(table, cfg, (12, [[1, 2]]), (10, [[2, 1]]))
    assert (table.get(0, 1) > table.get(0, 2)) == (strategy == "ib_aco")
    if strategy == "mmas":
        assert table.get(0, 1) == pytest.approx(0.025)
        assert table.get(0, 2) == pytest.approx(0.5)


@pytest.mark.parametrize("strategy", ["ib_aco", "gb_aco", "mmas"])
@pytest.mark.parametrize("enabled", [True, False])
def test_aco_seed_reproducibility(strategy, enabled):
    inst = example(demand=1)
    cfg = dict(strategy=strategy, max_iterations=5, update_pheromone=enabled, gamma=1)

    def run():
        events = []
        res = ACOSolver().solve(inst, 10, 42, cfg, events.append)
        assert res.stop_reason == StopReason.ITER_LIMIT and res.iterations == 5
        assert res.metadata["attempts"] == 50
        assert validate_routes(inst, res.routes, res.objective_int).is_feasible
        assert res.objective_int == 4
        assert events[0].event == "first_feasible"
        assert all(
            a.objective_int > b.objective_int for a, b in zip(events, events[1:], strict=False)
        )
        return res.routes, [(e.objective_int, e.iteration, e.routes) for e in events]

    assert run() == run()


def test_constraints_and_failure_budget():
    solver = ACOSolver()
    cfg = {"max_iterations": 2}
    assert solver.solve(example(), 10, 1, cfg).objective_int == 8
    for inst in [example(max_vehicles=1), example(deadline=8), example(demand=3)]:
        res = solver.solve(inst, 10, 1, cfg)
        assert res.status == SolveStatus.UNKNOWN and res.routes is None
        assert res.metadata["failures"] == 20
    assert solver.solve(example(), 0, 1, cfg).stop_reason == StopReason.TIME_LIMIT


@pytest.mark.parametrize(
    "config",
    [
        {"num_ants": 0},
        {"evaporation_rate": 0},
        {"alpha": -1},
        {"strategy": "bad"},
        {"gamma": float("nan")},
    ],
)
def test_invalid(config):
    with pytest.raises(ValueError):
        ACOConfig(**config)


@pytest.mark.parametrize("when", ["construct", "callback", "reinforce"])
@pytest.mark.parametrize("finish", [1.0, 1.5])
def test_clock_wins_even_on_final_iteration(monkeypatch, when, finish):
    from vrptw.solvers.aco import aco_solver, construction

    now = 0.0
    events, updates = [], []
    original = aco_solver.reinforce

    def construct(*args):
        nonlocal now
        solution = construction.construct(*args)
        if when == "construct":
            now = finish
        return solution

    def callback(point):
        nonlocal now
        events.append(point)
        if when == "callback":
            now = finish

    def update(*args):
        nonlocal now
        updates.append(True)
        original(*args)
        now = finish

    for module in (aco_solver, construction):
        monkeypatch.setattr(module, "perf_counter", lambda: now)
    monkeypatch.setattr(aco_solver, "reinforce", update)
    monkeypatch.setattr(aco_solver, "construct", construct)
    config = {"num_ants": 1, "max_iterations": 1}
    res = ACOSolver().solve(example(), 1, 42, config, callback)
    assert res.stop_reason == StopReason.TIME_LIMIT and res.iterations == 0
    assert res.metadata.get("stop_decision_sec") == finish
    assert res.metadata["attempts"] == 1 and res.solve_time_sec == finish
    assert bool(updates) == (when == "reinforce")
    if when == "construct":
        assert not events and res.routes is None and res.metadata["interrupted"] == 1
    else:
        assert events[0].iteration == 1 and res.objective_int == 8
        assert res.metadata["interrupted"] == 0


def test_runner_overhead_does_not_change_iteration_stop(monkeypatch):
    from vrptw.solvers.aco import aco_solver, construction

    # Start at 10, finish reinforcement at 10.75, return to the runner at 11.25.
    monkeypatch.setattr(runner, "perf_counter", iter([10.0, 11.25]).__next__)
    for module in (aco_solver, construction):
        monkeypatch.setattr(module, "perf_counter", lambda: 10.75)
    entry = dict(algorithm="aco", variant="ib", params=dict(num_ants=1, max_iterations=1))
    row, events = runner.execute(example(), entry, seed=42, budget=1.0)
    row.update(run_id="test", budget_sec=1.0)
    trace = [dict(asdict(point), run_id="test") for point in events]
    assert row["solve_time_sec"] == 1.25
    assert row["stop_reason"] == StopReason.ITER_LIMIT and row["iterations"] == 1
    validate_traces([row], trace, {"ib": 1})
    assert row["metadata"]["stop_decision_sec"] == 0.75

    row["stop_reason"] = "TIME_LIMIT"
    with pytest.raises(ValueError):
        validate_traces([row], trace, {"ib": 1})


def test_fractional_budget_cannot_time_out_before_its_recorded_duration(monkeypatch):
    from vrptw.solvers.aco import aco_solver, construction

    # 10.004 - 10.0 rounds to less than 0.004. The next clock read is past it.
    monkeypatch.setattr(runner, "perf_counter", iter([10.0, 10.01]).__next__)
    clock = iter([10.004, 10.005, 10.006, 10.007])
    for module in (aco_solver, construction):
        monkeypatch.setattr(module, "perf_counter", clock.__next__)
    entry = dict(algorithm="aco", variant="ib", params=dict(num_ants=1))
    row, events = runner.execute(example(), entry, seed=42, budget=0.004)
    assert row["stop_reason"] == StopReason.TIME_LIMIT and not events
    assert 0.004 <= row["metadata"]["stop_decision_sec"] <= row["solve_time_sec"]
    row.update(run_id="test", budget_sec=0.004)
    validate_traces([row], [], {"ib": 1})
