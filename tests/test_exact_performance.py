"""Fast checks for the paired benchmark, without timing gates in CI."""

import random
from dataclasses import replace
from itertools import permutations

import pytest
import yaml

from vrptw.core.schema import Customer, Instance, QuantizationSpec, SolveStatus, StopReason
from vrptw.core.validator import validate_routes
from vrptw.experiment.exact_performance import _summaries
from vrptw.solvers.registry import get_solver


def test_performance_config_matches_benchmark(repo_root):
    main, perf = [
        yaml.safe_load((repo_root / "configs" / f"{name}.yaml").read_text())
        for name in ("main_benchmark", "exact_performance")
    ]
    for key in (
        "dataset_config",
        "scales",
        "instances",
        "time_budget_sec_by_scale",
        "exact_verifier",
    ):
        assert perf[key] == main[key]
    assert perf["solvers"] == [s for s in main["solvers"] if s["algorithm"] == "exact_dp"]
    assert perf["execution"]["num_threads"] == main["execution"]["num_threads"] == 1
    assert perf["execution"]["deterministic_seeds"] == [42]
    assert perf["split"] == main["split"] == "test"


def test_summary_retains_outliers_and_rejects_broken_pairs():
    rows = [
        dict(scale=10, instance_id="A", repeat_idx=i, objective_int=12, dp_s=t, cpsat_s=4)
        for i, t in enumerate([1, 1, 1, 1, 96])
    ]
    instances, scales = _summaries(rows, "cpsat")
    assert instances[0]["dp_mean_s"] == 20
    assert instances[0]["dp_median_s"] == 1
    assert instances[0]["dp_stdev_s"] == pytest.approx(42.48529157)
    assert scales[0]["mean_ratio"] == 0.2
    assert scales[0]["median_instance_ratio"] == 4
    for broken in (
        rows[:-1],
        [*rows[:-1], rows[0]],
        [*rows[:-1], dict(rows[-1], dp_s=0)],
        [*rows[:-1], dict(rows[-1], objective_int=99)],
    ):
        with pytest.raises(ValueError):
            _summaries(broken, "cpsat")


def test_prefix_kernels_are_distinct(grouped):
    # A 12-customer diagnostic, never counted as a full-scale benchmark.
    from time import perf_counter

    from vrptw.solvers.exact.optimized_dp import partition, small_pool

    x = grouped(12)
    deadline = perf_counter() + 5
    cols = small_pool(x, deadline)
    complete = partition(cols, 12, 3, deadline)
    full_load = {m: v for m, v in cols.items() if m.bit_count() == 4}
    assert partition(full_load, 12, 3, deadline)[0] == complete[0] == 480
    assert len(full_load) == 3 < len(cols)


def test_exact_random_windows_vs_enumeration():
    # 5 customers, at most two vehicles: enumerate all orderings and split positions.
    rng = random.Random(42)
    statuses = set()
    for _ in range(24):
        xs = [0, *rng.sample(range(1, 13), 5)]
        nodes = [Customer(0, 0, 0, 0, 0, 0, 40, 0)]
        for i, x in enumerate(xs[1:], 1):
            a = rng.randint(0, 24)
            nodes.append(Customer(i, i, x, 0, 1, a, a + rng.randint(2, 12), 2))
        matrix = tuple(tuple(abs(x - y) for y in xs) for x in xs)
        inst = Instance("random", 5, 2, 3, QuantizationSpec(), tuple(nodes), matrix)
        # The capacity forces a 2+3 split (order of the two vehicles is immaterial).
        optimum = min(
            (
                check.recomputed_objective_int
                for p in permutations(range(1, 6))
                if (check := validate_routes(inst, [p[:2], p[2:]], None)).is_feasible
            ),
            default=None,
        )
        expected = SolveStatus.INFEASIBLE if optimum is None else SolveStatus.OPTIMAL
        statuses.add(expected)
        for algorithm in ("exact_dp", "exact_cpsat"):
            result = get_solver(algorithm).solve(inst, 5, 42, {})
            assert result.status == expected
            assert result.objective_int == result.best_bound_int == optimum
    assert statuses == {SolveStatus.OPTIMAL, SolveStatus.INFEASIBLE}


@pytest.mark.parametrize("algorithm", ["exact_dp", "exact_cpsat"])
def test_expired_deadline_and_insufficient_capacity(algorithm, grouped):
    inst = grouped(100)
    solver = get_solver(algorithm)
    late = solver.solve(inst, 1e-6, 42, {}, start_time=0.0)
    assert late.status == SolveStatus.UNKNOWN and late.stop_reason == StopReason.TIME_LIMIT
    assert late.routes is late.objective_int is None
    over = replace(inst, vehicle_capacity=1)
    result = solver.solve(over, 1, 42, {})
    assert result.status == SolveStatus.INFEASIBLE
    assert result.stop_reason == StopReason.PROVEN_INFEASIBLE
