import json
from dataclasses import replace

import pytest

from vrptw.core.schema import QuantizationSpec, SolveStatus
from vrptw.core.validator import validate_routes
from vrptw.solvers.registry import get_solver


@pytest.mark.parametrize("scale", [10, 25, 50, 100])
def test_exact_dp_all_scales(grouped, scale: int):
    instance = grouped(scale)
    solver = get_solver("exact_dp")
    result = solver.solve(instance, 30, 42, {})
    assert result.status == SolveStatus.OPTIMAL
    k = (scale + 3) // 4
    assert result.best_bound_int == result.objective_int == 40 * k * (k + 1)
    report = validate_routes(instance, result.routes, result.objective_int)
    assert report.is_feasible and report.objective_matches_reported
    assert solver.solve(instance, 0, 42, {}).status == SolveStatus.UNKNOWN
    impossible = replace(instance, max_vehicles=0)
    assert solver.solve(impossible, 5, 42, {}).status == SolveStatus.INFEASIBLE


def test_limits_and_bit_boundaries(grouped):
    from time import perf_counter

    from vrptw.solvers.exact.optimized_dp import small_pool

    inst = grouped(100)
    with pytest.raises(TimeoutError):
        small_pool(inst, 0)
    pool = small_pool(inst, perf_counter() + 5)
    assert len(pool) == 25 * 15
    for j in [1, 64, 65, 100]:
        assert pool[1 << (j - 1)] == (2 * inst.distance_matrix_int[0][j], [j])
    assert (1 << 63) | (1 << 64) not in pool


def test_brute_force_small_multivehicle():
    import random
    from itertools import permutations

    from vrptw.core.schema import Customer, Instance
    from vrptw.experiment.exact_verification import verify_cpsat_vs_dp10

    rng = random.Random(42)
    for _ in range(8):
        xs = [0, *rng.sample(range(-15, 16), 5)]
        nodes = tuple(Customer(i, i, x, 0, int(i > 0), 0, 100, 0) for i, x in enumerate(xs))
        matrix = tuple(tuple(abs(x - y) for x in xs) for y in xs)
        inst = Instance("small", 5, 2, 3, QuantizationSpec(), nodes, matrix)

        def cost(route, dist=matrix):
            return sum(dist[i][j] for i, j in zip((0, *route), (*route, 0), strict=True))

        optimum = min(cost(p[:2]) + cost(p[2:]) for p in permutations(range(1, 6)))
        row = verify_cpsat_vs_dp10(inst)
        assert row.passed and row.dp_objective_int == optimum


def test_no_return_and_single_customer(grouped):
    i = grouped(1)
    late = replace(i, nodes=(replace(i.depot, due_date_int=100), i.nodes[1]))
    for name in ("exact_dp", "exact_cpsat"):
        s = get_solver(name)
        assert s.solve(i, 5, 42, {}).objective_int == 2 * i.distance_matrix_int[0][1]
        assert s.solve(late, 5, 42, {}).status == SolveStatus.INFEASIBLE
        assert s.solve(i, 0, 42, {}).status == SolveStatus.UNKNOWN
        with pytest.raises(ValueError):
            s.solve(replace(i, nodes=(i.depot,)), 5, 42, {})


def test_main_config_and_verified_reference(repo_root, tmp_path, regression_data):
    """Replay the production DP-only path, including preprocessing and audit."""

    import yaml

    from vrptw.experiment.audit import validate_batch_dir
    from vrptw.experiment.runner import run_experiment_batch

    cfg = yaml.safe_load((repo_root / "configs/main_benchmark.yaml").read_text())
    assert [s["algorithm"] for s in cfg["solvers"]] == ["exact_dp", "heuristic", "aco", "lns"]
    assert cfg["exact_verifier"]["algorithm"] == "exact_cpsat"
    cfg["output_root"] = str(tmp_path)
    cfg["dataset_config"] = str(regression_data)
    path = tmp_path / "batch.yaml"
    path.write_text(yaml.safe_dump(cfg))
    batch = run_experiment_batch(path, exact_only=True)
    expected = {
        (f"SYNTH{n}", n): 40 * ((n + 3) // 4) * ((n + 3) // 4 + 1) for n in (10, 25, 50, 100)
    }
    actual = list(map(json.loads, (batch / "runs.jsonl").read_text().splitlines()))
    assert len(actual) == len(expected)
    for r in actual:
        assert r["algorithm"] == "exact_dp" and r["status"] == "OPTIMAL"
        assert (
            r["objective_int"]
            == r["best_bound_int"]
            == expected.pop((r["instance_id"], r["scale"]))
        )
    assert not expected and validate_batch_dir(batch).passed


def test_comparison_requires_two_proofs(grouped):
    from vrptw.experiment.exact_verification import verify_cpsat_vs_dp10

    i = grouped(10)
    row = verify_cpsat_vs_dp10(i)
    assert row.passed
    assert not replace(row, cpsat_status=SolveStatus.FEASIBLE).passed
    assert not replace(row, dp_bound=0).passed
    assert not replace(row, dp_valid=False).passed
    assert not verify_cpsat_vs_dp10(i, budget_sec=0).passed
    with pytest.raises(ValueError, match="zero gap"):
        get_solver("exact_cpsat").solve(i, 1, 42, {"absolute_gap_limit": 1})
