"""Archive checks use synthetic rows and never open an experiment directory."""

import csv

import pytest


@pytest.fixture
def archive(monkeypatch, repo_root):
    monkeypatch.syspath_prepend(str(repo_root))
    from scripts import archive_aco_study

    return archive_aco_study


def test_only_replace_original_lock(archive, tmp_path):
    default, backup, final = [tmp_path / name for name in ("default", "backup", "final")]
    default.write_bytes(b"changed")
    backup.write_bytes(b"original")
    final.write_bytes(b"final")
    with pytest.raises(ValueError, match="default lock changed"):
        archive.activate(default, backup, final)
    assert default.read_bytes() == b"changed"
    default.write_bytes(backup.read_bytes())
    for _ in range(2):
        archive.activate(default, backup, final)
    assert default.read_bytes() == b"final"
    assert backup.read_bytes() == b"original"


def test_export_rejects_duplicate_pairs_and_ids(archive, tmp_path, monkeypatch):
    monkeypatch.setattr(archive, "CSV", tmp_path / "all_runs.csv")
    monkeypatch.setattr(archive, "EXPECTED", {1: 1, 2: 1})
    row = dict(stage=1, instance_id="map", variant="mmas", seed=142, run_id="old")
    for other in (dict(row, run_id="new"), dict(row, stage=2)):
        with pytest.raises(ValueError, match="duplicate runs"):
            archive.export_csv([row, other])
    assert not archive.CSV.exists()
    archive.export_csv([row, dict(row, stage=2, run_id="new")])
    with archive.CSV.open(encoding="utf-8-sig", newline="") as stream:
        assert [r["run_id"] for r in csv.DictReader(stream)] == ["old", "new"]


def test_replacement_lineage_and_timing_limit(archive):
    batch = dict(
        instance_id="map", current={"batch": "v2"}, original={"batch": "v1"}, action="rerun"
    )
    row = dict(
        run_id="new",
        instance_id="map",
        scale=25,
        variant="mmas",
        seed=142,
        validation=dict(is_feasible=True, objective_matches_reported=True),
        status="FEASIBLE",
        metadata={},
        budget_sec=10,
        solve_time_sec=20,
    )
    result = archive.export_row(2, batch, row, {})
    assert (result["batch_id"], result["original_batch_id"]) == ("v2", "v1")
    assert result["source_study"] == archive.V2.name
    for change in (
        dict(solve_time_sec=20.01),
        dict(status="UNKNOWN"),
        dict(validation=dict(is_feasible=False)),
    ):
        with pytest.raises(ValueError, match="new"):
            archive.export_row(2, batch, dict(row, **change), {})
