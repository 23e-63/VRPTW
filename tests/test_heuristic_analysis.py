"""Regression tests for paired batch summaries."""

import json
from pathlib import Path
from typing import Any

from vrptw.analysis.insertion_vs_ls import extract_insertion_vs_ls, summarize_pairs
from vrptw.analysis.tables import summarize_batch_tables


def _run(algorithm: str, instance: str, **fields: Any) -> dict[str, Any]:
    return dict(
        {
            "scale": 10,
            "algorithm": algorithm,
            "variant": "default",
            "instance_id": instance,
            "seed": 42,
            "repeat_idx": 0,
            "status": "OPTIMAL",
            "objective_int": 50,
            "best_bound_int": 50,
            "total_distance": 50.0,
            "num_vehicles": 1,
            "solve_time_sec": 0.1,
            "validation": {
                "is_feasible": True,
                "objective_matches_reported": True,
                "num_vehicles": 1,
            },
        },
        **fields,
    )


def test_exact_summaries_pair_feasible_routes_and_count_dual_proofs(tmp_path: Path) -> None:
    dp, cp = "exact_dp", "exact_cpsat"
    runs = [
        _run(dp, "both_proven"),
        _run(cp, "both_proven"),
        _run(dp, "nonoptimal"),
        _run(cp, "nonoptimal", status="FEASIBLE", best_bound_int=40),
        _run(dp, "disagreement"),
        _run(cp, "disagreement", objective_int=40, best_bound_int=40),
        _run(dp, "wrong_seed"),
        _run(cp, "wrong_seed", seed=142),
        _run(dp, "wrong_repeat"),
        _run(cp, "wrong_repeat", repeat_idx=1),
        _run(dp, "invalid_objective"),
        _run(
            cp,
            "invalid_objective",
            validation={
                "is_feasible": True,
                "objective_matches_reported": False,
                "num_vehicles": 1,
            },
        ),
    ]
    (tmp_path / "runs.jsonl").write_text(
        "".join(json.dumps(run) + "\n" for run in runs), encoding="utf-8"
    )
    rows = summarize_batch_tables(tmp_path)
    assert {row["algorithm"] for row in rows} == {dp, cp}
    assert all(row["paired_runs"] == 3 and row["paired_proven_optimal_runs"] == 1 for row in rows)


def test_insertion_summaries_keep_variants_separate(repo_root: Path) -> None:
    batch = repo_root / "results/published/tuning/heuristic/r1g3_operator_order"
    rows = summarize_pairs(extract_insertion_vs_ls(batch))
    assert {
        (row["scale"], row["variant"], row["valid_pairs"], row["mean_final_distance"])
        for row in rows
    } == {(25, "relocate_first", 50, 534.42), (25, "two_opt_first", 50, 535.40)}


def test_batch_summaries_keep_heuristic_and_same_algorithm_pairs(repo_root: Path) -> None:
    results = repo_root / "results/published"
    tuning = summarize_batch_tables(results / "tuning/heuristic/r1g3_operator_order")
    test = summarize_batch_tables(results / "heuristic/r1g3_independent_test")
    assert [row["paired_runs"] for row in tuning] == [50, 50]
    assert [row["paired_runs"] for row in test] == [20, 20, 20, 20]
