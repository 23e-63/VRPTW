import json
from dataclasses import replace
from pathlib import Path

import pytest

from vrptw.core.data_loader import load_raw_instance
from vrptw.core.schema import QuantizationSpec, SolveStatus
from vrptw.core.validator import validate_routes
from vrptw.solvers.registry import get_solver


@pytest.mark.parametrize("scale", [10, 25, 50, 100])
def test_exact_dp_all_scales(repo_root: Path, scale: int):
    base = "processed/n10" if scale == 10 else "raw"
    instance = load_raw_instance(repo_root / f"data/{base}/C101_{scale:03}.xml", QuantizationSpec())
    solver = get_solver("exact_dp")
    solver.prepare(instance)
    result = solver.solve(instance, 30, 42, {})
    assert result.status == SolveStatus.OPTIMAL
    assert result.best_bound_int == result.objective_int
    report = validate_routes(instance, result.routes, result.objective_int)
    assert report.is_feasible and report.objective_matches_reported
    if scale == 10:
        refs = json.loads((repo_root / "data/reference/c1_n10_solutions.json").read_text())
        assert result.objective_int == refs[0]["total_distance"]
    else:
        assert result.metadata["pricing_rounds"] >= 1
    assert solver.solve(instance, 0, 42, {}).status == SolveStatus.UNKNOWN
    impossible = replace(instance, max_vehicles=0)
    assert solver.solve(impossible, 5, 42, {}).status == SolveStatus.INFEASIBLE


def test_limits_and_bit_boundaries(repo_root):
    from vrptw.solvers.exact.pricing import price

    inst = load_raw_instance(repo_root / "data/raw/C104_100.xml", QuantizationSpec())
    solver = get_solver("exact_dp")
    result = solver.solve(inst, 30, 42, {"max_iterations": 0})
    assert result.status == SolveStatus.FEASIBLE
    assert result.best_bound_int is None
    assert validate_routes(inst, result.routes, result.objective_int).is_feasible
    for j in [1, 64, 65, 100]:
        weights = [-1000000] * 100
        weights[j - 1] = inst.distance_matrix_int[0][j] * 2000 + 1
        assert set(price(inst, weights, 0, -1, 2, 15)) == {1 << (j - 1)}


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


def test_no_return_and_single_customer(repo_root):
    i = load_raw_instance(repo_root / "data/raw/C101_025.xml", QuantizationSpec(), [1])
    late = replace(i, nodes=(replace(i.depot, due_date_int=100), i.nodes[1]))
    for name in ("exact_dp", "exact_cpsat"):
        s = get_solver(name)
        assert s.solve(i, 5, 42, {}).objective_int == 2 * i.distance_matrix_int[0][1]
        assert s.solve(late, 5, 42, {}).status == SolveStatus.INFEASIBLE
        assert s.solve(i, 0, 42, {}).status == SolveStatus.UNKNOWN
        with pytest.raises(ValueError):
            s.solve(replace(i, nodes=(i.depot,)), 5, 42, {})


def test_main_config_and_verified_reference(repo_root, tmp_path):
    """Replay the production DP-only path, including preprocessing and audit."""
    import csv

    import yaml

    from vrptw.experiment.audit import validate_batch_dir
    from vrptw.experiment.runner import run_experiment_batch

    cfg = yaml.safe_load((repo_root / "configs/main_benchmark.yaml").read_text())
    assert [s["algorithm"] for s in cfg["solvers"]] == ["exact_dp", "heuristic", "aco", "lns"]
    assert cfg["exact_verifier"]["algorithm"] == "exact_cpsat"
    cfg["output_root"] = str(tmp_path)
    path = tmp_path / "batch.yaml"
    path.write_text(yaml.safe_dump(cfg))
    batch = run_experiment_batch(path, exact_only=True)
    with (repo_root / "data/reference/c1_exact_objectives.csv").open() as f:
        expected = {
            (r["instance_id"], int(r["scale"])): int(r["objective_int"]) for r in csv.DictReader(f)
        }
    assert len(expected) == 36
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


def test_comparison_requires_two_proofs(repo_root):
    from vrptw.experiment.exact_verification import verify_cpsat_vs_dp10

    i = load_raw_instance(repo_root / "data/processed/n10/C101_010.xml", QuantizationSpec())
    row = verify_cpsat_vs_dp10(i)
    assert row.passed
    assert not replace(row, cpsat_status=SolveStatus.FEASIBLE).passed
    assert not replace(row, dp_bound=0).passed
    assert not replace(row, dp_valid=False).passed
    assert not verify_cpsat_vs_dp10(i, budget_sec=0).passed
    with pytest.raises(ValueError, match="zero gap"):
        get_solver("exact_cpsat").solve(i, 1, 42, {"absolute_gap_limit": 1})
