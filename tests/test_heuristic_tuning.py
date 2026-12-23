"""Regression tests for tuning decisions and frozen-selection replay."""

import csv
import json
from pathlib import Path
from shutil import copyfile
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


@pytest.fixture
def official_batch(repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(repo_root)
    published = repo_root / "results/published/tuning/heuristic/r1g3_operator_order"
    batch = tmp_path / "batch"
    batch.mkdir()
    for name in ("run_meta.json", "runs.jsonl", "traces.jsonl"):
        copyfile(published / name, batch / name)
    return batch


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ("same_id", "unregistered frozen tuning input"),
        ("duplicate", "Duplicate"),
        ("missing", "Incomplete frozen tuning inputs"),
        ("checksum", "input checksum mismatch"),
    ],
)
def test_official_scoring_rejects_changed_frozen_inputs(
    official_batch: Path, dataset_config_path: Path, tmp_path: Path, change: str, error: str
) -> None:
    meta_file = official_batch / "run_meta.json"
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    first = meta["inputs"][0]
    if change == "same_id":
        replacement = tmp_path / "replacement.json"
        instance = json.loads(Path(first["path"]).read_text(encoding="utf-8"))
        instance["vehicle_capacity"] *= 2
        replacement.write_text(json.dumps(instance), encoding="utf-8")
        first.update(path=str(replacement), sha256=sha256(replacement))
    elif change == "duplicate":
        meta["inputs"][1] = first
    elif change == "missing":
        meta["inputs"].pop()
    else:
        first["sha256"] = "0" * 64
    meta_file.write_text(json.dumps(meta), encoding="utf-8")
    if change == "same_id":
        assert tuning.validate_batch_dir(official_batch).passed
    output = tmp_path / "analysis"
    with pytest.raises(ValueError, match=error):
        tuning.summarize_official(official_batch, dataset_config_path, output)
    assert not (output / "selected.json").exists()


@pytest.mark.parametrize("flag", ["is_feasible", "objective_matches_reported"])
def test_official_scoring_rejects_false_logged_validation(
    official_batch: Path, dataset_config_path: Path, tmp_path: Path, flag: str
) -> None:
    runs_file = official_batch / "runs.jsonl"
    first, *remaining = runs_file.read_text(encoding="utf-8").splitlines()
    row = json.loads(first)
    row["validation"][flag] = False
    runs_file.write_text("\n".join([json.dumps(row), *remaining]) + "\n", encoding="utf-8")
    assert tuning.validate_batch_dir(official_batch).passed
    output = tmp_path / "analysis"
    with pytest.raises(ValueError, match=row["run_id"]):
        tuning.summarize_official(official_batch, dataset_config_path, output)
    assert not (output / "selected.json").exists()


@pytest.mark.parametrize("change", ["empty_trace", "missing_point", "snapshot", "variant_initial"])
def test_official_scoring_requires_complete_matching_traces(
    official_batch: Path, dataset_config_path: Path, tmp_path: Path, change: str
) -> None:
    traces_file = official_batch / "traces.jsonl"
    traces = traces_file.read_text(encoding="utf-8").splitlines()
    expected_error = "official tuning trace"
    if change == "empty_trace":
        traces_file.write_text("", encoding="utf-8")
    elif change == "missing_point":
        traces_file.write_text("\n".join([traces[0], *traces[2:]]) + "\n", encoding="utf-8")
    else:
        runs_file = official_batch / "runs.jsonl"
        first, *remaining = runs_file.read_text(encoding="utf-8").splitlines()
        run = json.loads(first)
        snapshot = run["stage_snapshots"]["initial"]
        fields = ("routes", "objective_int", "total_distance", "num_vehicles")
        snapshot.update({name: run[name] for name in fields})
        runs_file.write_text("\n".join([json.dumps(run), *remaining]) + "\n", encoding="utf-8")
        if change == "variant_initial":
            trace = json.loads(traces[0])
            trace.update({name: run[name] for name in fields})
            traces[0] = json.dumps(trace)
            traces_file.write_text("\n".join(traces) + "\n", encoding="utf-8")
            expected_error = "Insertion snapshots differ"

    assert tuning.validate_batch_dir(official_batch).passed
    output = tmp_path / "analysis"
    with pytest.raises(ValueError, match=expected_error):
        tuning.summarize_official(official_batch, dataset_config_path, output)
    assert not (output / "selected.json").exists()
