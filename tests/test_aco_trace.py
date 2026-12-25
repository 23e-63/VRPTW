"""Consistency checks for ACO attempt counts and stopping times."""

import pytest

from vrptw.experiment.aco_trace import validate_traces


@pytest.fixture
def run():
    row = dict(
        run_id="r",
        variant="ib",
        iterations=1,
        solve_time_sec=1.25,
        budget_sec=1.0,
        stop_reason="TIME_LIMIT",
        status="FEASIBLE",
        routes=[[1]],
        objective_int=4,
        metadata=dict(attempts=11, failures=0, interrupted=0, first_feasible_sec=0.5, best_sec=0.5),
    )
    point = dict(run_id="r", iteration=1, elapsed_sec=0.5, event="first_feasible", objective_int=4)
    return row, point


def test_unknown_cannot_hide_a_completed_success(run):
    row, _ = run
    row.update(status="UNKNOWN", routes=None, objective_int=None)
    md = row["metadata"]
    md.update(first_feasible_sec=None, best_sec=None, interrupted=1, failures=10)
    validate_traces([row], [], {"ib": 10})
    md["failures"] = 9
    with pytest.raises(ValueError):
        validate_traces([row], [], {"ib": 10})


def test_first_feasible_requires_all_prior_rounds_to_have_failed(run):
    row, point = run
    point["iteration"] = 2
    row["metadata"]["failures"] = 10
    validate_traces([row], [point], {"ib": 10})
    row["metadata"]["failures"] = 9
    with pytest.raises(ValueError):
        validate_traces([row], [point], {"ib": 10})


@pytest.mark.parametrize("decision", [None, True, float("nan"), 0.99, 1.26])
def test_time_limit_must_be_decided_between_deadline_and_return(run, decision):
    row, point = run
    row["metadata"]["stop_decision_sec"] = decision
    with pytest.raises(ValueError):
        validate_traces([row], [point], {"ib": 10})


def test_improvement_cannot_arrive_after_iteration_stop(run):
    row, point = run
    row.update(stop_reason="ITER_LIMIT", solve_time_sec=0.75)
    row["metadata"].update(attempts=10, stop_decision_sec=0.4)
    with pytest.raises(ValueError):
        validate_traces([row], [point], {"ib": 10})


def test_construction_at_the_deadline_cannot_emit_a_solution(run):
    row, point = run
    point["elapsed_sec"] = 1.0
    row["metadata"].update(first_feasible_sec=1.0, best_sec=1.0, stop_decision_sec=1.0)
    with pytest.raises(ValueError):
        validate_traces([row], [point], {"ib": 10})
