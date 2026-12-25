"""No test partition is accessed. Exercise report generation with paired fixtures."""

from dataclasses import asdict

import pytest

from vrptw.analysis import aco_plots
from vrptw.analysis.aco_ranking import select
from vrptw.experiment import aco_tuning as tuning
from vrptw.solvers.aco.config import ACOConfig


@pytest.mark.parametrize(
    "source", ["core/schema.py", "core/route_audit.py", "solvers/aco/pheromone.py"]
)
def test_published_lock_rejects_unreviewed_changes(monkeypatch, source):
    assert tuning.locked(tuning.LOCK)["decision"]["selected"] == "mmas_a10_b20_g00_r01"
    changed = {**tuning.solver_hashes(), source: "modified"}
    monkeypatch.setattr(tuning, "solver_hashes", lambda: changed)
    with pytest.raises(ValueError, match="Frozen"):
        tuning.locked(tuning.LOCK)


def test_frozen_config_rejects_drift(tmp_path):
    protocol = tuning.read(tuning.PROTOCOL)
    baseline = ACOConfig()
    candidate = ACOConfig(strategy="gb_aco")
    ranking = [
        dict(variant=tuning.name(cfg), frequency=f, feasibility=1)
        for cfg, f in [(candidate, 0.8), (baseline, 0.2)]
    ]
    lock = dict(
        **tuning.fingerprint(),
        solver_hashes=tuning.solver_hashes(),
        dataset=tuning.sha256(tuning.Path("data/dataset.yaml")),
        baseline=asdict(baseline),
        params=asdict(candidate),
        ranking=ranking,
        decision=select(ranking, tuning.name(baseline), 0.7),
        seeds=protocol["seeds"]["test"],
        budgets=protocol["budget_sec"],
    )
    path = tmp_path / "lock.json"
    tuning.save(path, lock)
    assert tuning.validate_parameters(tuning.read(path))["params"] == asdict(candidate)
    lock["params"]["num_ants"] = 5
    bad = tmp_path / "bad.json"
    tuning.save(bad, lock)
    with pytest.raises(ValueError, match="Frozen"):
        tuning.validate_parameters(tuning.read(bad))


@pytest.mark.parametrize("ablation", [False, True])
def test_comparison_export(tmp_path, monkeypatch, ablation):
    names = ["fixed_uniform_pheromone", "pheromone_update"] if ablation else ["base", "chosen"]
    config = dict(
        experiment_name="ablation_aco_pheromone" if ablation else "test_aco",
        split="test",
        solvers=[dict(variant=k, params={}) for k in names],
        execution=dict(stochastic_seeds=[42]),
    )
    tuning.save(
        tmp_path / "run_meta.json",
        dict(
            config=config,
            inputs=[{}] * 80,
            batch_id="fixture",
            git_commit="fixture",
            git_dirty=True,
            dataset_sha256="fixture",
        ),
    )
    rows = []
    for n in [10, 25, 50, 100]:
        for i in range(20):
            for j, k in enumerate(names):
                failed = n == 100 and j == 1
                rows.append(
                    dict(
                        variant=k,
                        scale=n,
                        instance_id=f"M{n}_{i}",
                        seed=42,
                        status="UNKNOWN" if failed else "FEASIBLE",
                        routes=None,
                        objective_int=None if failed else 120 - j,
                        validation=dict(is_feasible=True, objective_matches_reported=True),
                        num_vehicles=None if failed else 1,
                        solve_time_sec=0.1,
                        metadata=dict(attempts=2, first_feasible_sec=None if failed else 0.01),
                    )
                )
    monkeypatch.setattr(aco_plots, "checked", lambda *_: rows)
    aco_plots.analyze_batch(tmp_path)
    assert len((tmp_path / "figures" / "pairs.csv").read_text().splitlines()) == 81
    assert len(list((tmp_path / "figures").glob("*.png"))) == 1
