"""Regression tests for tuning decisions and frozen-selection replay."""

import csv
import json
from pathlib import Path
from typing import Any

import pytest

from vrptw.core.data_loader import load_processed_instance, sha256
from vrptw.experiment import heuristic_tuning as tuning


def test_supplemental_probe_reopens_discarded_interval() -> None:
    steps: list[dict[str, Any]] = []
    measured: dict[int, str] = {}

    def measure(value: int, role: str, step: int) -> tuning.Evaluation:
        measured[value] = role
        return tuning.Evaluation(
            str(value),
            {},
            [
                {
                    "valid": True,
                    "objective_int": {4: 10, 8: 20, 10: 1}[value],
                }
            ],
        )

    tuning.search_interval(list(range(13)), 3, measure, lambda **row: steps.append(row))
    assert measured == {4: "left_probe", 8: "right_probe", 10: "discarded_midpoint"}
    assert steps[0]["proposed_side"] == "left" and steps[0]["reopened"]
    assert (steps[0]["next_low"], steps[0]["next_high"]) == (4, 12)


def test_duplicate_outcomes_share_a_representative() -> None:
    def evaluation(name: str, scores: list[int | None]) -> tuning.Evaluation:
        return tuning.Evaluation(
            name, {}, [{"valid": score is not None, "objective_int": score} for score in scores]
        )

    baseline = evaluation("default", [10, 8])
    first = evaluation("first", [9, 8])
    twin = evaluation("twin", [9, 8])
    failed = evaluation("failed", [1, None])
    distinct, representatives = tuning.distinct_profiles([baseline, first, twin, failed], 2)
    assert distinct == [baseline, first]
    assert representatives == {"default": "default", "first": "first", "twin": "first"}
    assert tuning.points(distinct).tolist() == [[0, 1], [2, 1]]


def test_registered_bootstrap_counts_only_unique_winners(tmp_path: Path) -> None:
    rows = [{"instance_id": "example", "valid": True, "objective_int": 10}]
    baseline = tuning.Evaluation("default", {}, rows)
    tied = tuning.Evaluation("candidate", {}, rows)
    selected, _, frequency = tuning.select(
        [baseline, tied],
        {
            "seed": 142,
            "bootstrap_seed": 50401,
            "bootstrap_replicates": 10,
            "minimum_selection_frequency": 0.7,
        },
        tmp_path,
    )
    assert selected is baseline and frequency == 0
    with (tmp_path / "bootstrap_draws.csv").open(encoding="utf-8-sig", newline="") as source:
        draws = list(csv.DictReader(source))
    assert len(draws) == 10 and all(row["winner"] == "" for row in draws)


def test_holdout_can_read_a_saved_selection(
    regression_data: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = regression_data.parent / "processed/test/n10/SYNTH10.json"
    case = tuning.Case(load_processed_instance(path), path, sha256(path))
    monkeypatch.setattr(tuning, "load_cases", lambda dataset, split, seed: [case])
    locked = json.loads(
        json.dumps(
            dict(
                study="official",
                dataset_sha256=sha256(path),
                baseline={},
                selected={"max_moves": 0},
                solver_sha256=tuning.solver_fingerprints(),
                test_execution={"seed": 42, "budget_sec_by_scale": {10: 30}},
            )
        )
    )
    output = tmp_path / "holdout"
    tuning.evaluate_holdout(path, locked, output)
    assert "ITER_LIMIT" in (output / "runs.csv").read_text(encoding="utf-8-sig")
    assert (output / "paired_comparison.png").is_file()
    assert tuning.validate_batch_dir(output).passed
