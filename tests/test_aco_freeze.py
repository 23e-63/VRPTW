"""New studies may record a decision without replacing the published ACO lock."""

from shutil import copyfile

import pytest

from vrptw import cli
from vrptw.experiment import aco_tuning as tuning
from vrptw.experiment.aco_evidence import TUNING


@pytest.fixture
def completed_study(tmp_path, monkeypatch):
    """Reuse the recorded decision and finalists without repeating 9,150 solves."""
    root = tmp_path / "study"
    for name in (
        "study_config.json",
        "plan.json",
        "candidates.json",
        "stage_3/ranking.json",
        "summary/selected_config.json",
    ):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        copyfile(TUNING / name, root / name)
    for path in (TUNING / "stage_3/completed").glob("*.json"):
        meta = TUNING / "stage_3/batches" / tuning.read(path)["batch"] / "run_meta.json"
        for source in (path, meta):
            dest = root / source.relative_to(TUNING)
            dest.parent.mkdir(parents=True, exist_ok=True)
            copyfile(source, dest)
    decision = tuning.read(TUNING / "summary/selection.json")
    monkeypatch.setattr(tuning, "study", lambda *args, **kwargs: decision)
    monkeypatch.setattr(tuning, "plan", lambda spec: tuning.read(root / "plan.json"))
    monkeypatch.setattr(tuning, "PROTOCOL", tuning.PROTOCOL.resolve())
    monkeypatch.setattr(tuning, "SEARCH", tuning.SEARCH.resolve())
    return root


@pytest.mark.parametrize("finalize", [False, True])
def test_cli_writes_local_draft_with_published_lock_present(
    completed_study, tmp_path, monkeypatch, capsys, finalize
):
    published = tuning.LOCK.read_bytes()
    draft = completed_study / "aco_lock.draft.json"
    with monkeypatch.context() as local:
        local.chdir(tmp_path)
        tuning.LOCK.parent.mkdir()
        tuning.LOCK.write_bytes(published)
        args = ["--study-dir", str(completed_study)]
        if finalize:
            local.setattr(cli, "analyze_aco_main", lambda argv: None)
            cli.tune_aco_main([*args, "--finalize"])
        else:
            cli.freeze_aco_main(args)
        assert tuning.LOCK.read_bytes() == published
    assert str(draft) in capsys.readouterr().out
    lock = tuning.validate_parameters(tuning.read(draft))
    assert lock["study"] == completed_study.as_posix()
    assert len(lock["batches"]) == 50
    with pytest.raises(ValueError, match="Frozen ACO lock"):
        tuning.locked(draft)


def test_freeze_cannot_create_missing_official_lock(completed_study, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="official"):
        tuning.freeze(completed_study, dest=tuning.LOCK.resolve())
    assert not tuning.LOCK.exists()
