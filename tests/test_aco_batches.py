"""Exercise recovery only on public tuning data, with tiny budgets."""

import pytest


@pytest.fixture
def batches(repo_root, monkeypatch):
    monkeypatch.syspath_prepend(str(repo_root))
    from scripts import aco_batches

    return aco_batches


def fixture_map(b, tmp_path):
    a = b.aco
    path, instance = a.inputs(b.DATA, [25], [], split="tune")[0]
    name = instance.instance_id
    lock = a.locked(a.LOCK)
    plan = dict(
        a.fingerprint(),
        dataset=a.sha256(b.DATA),
        maps={name: dict(scale=25, sha256=a.sha256(path))},
        optima={},
    )
    cfg = a.batch_config(
        str(b.DATA),
        "tune",
        [25],
        [name],
        [42, 43, 44],
        {25: 0.015},
        {"ib": lock["baseline"], "mmas": lock["params"]},
        tmp_path / "batches",
    )
    return cfg, plan


def test_serial_resume(tmp_path, batches, monkeypatch):
    b = batches
    cfg, plan = fixture_map(b, tmp_path)
    starts = []

    def record(*args):
        starts.append(args)

    real = b.outliers
    monkeypatch.setattr(b, "outliers", lambda rows: [{"seconds": 100}] if len(starts) == 1 else [])
    path, rows = b.run_map(tmp_path, cfg, plan, record)
    assert len(rows) == 6 and len(starts) == 2
    assert len(list((tmp_path / "rejected").glob("*.json"))) == 1
    monkeypatch.setattr(b, "outliers", real)
    assert b.run_map(tmp_path, cfg, plan, record)[0] == path and len(starts) == 2
    (path / "runs.jsonl").write_text("")
    with pytest.raises(ValueError, match="Receipt"):
        b.run_map(tmp_path, cfg, plan, record)


def test_pause_after_three(tmp_path, batches, monkeypatch):
    cfg, plan = fixture_map(batches, tmp_path)
    monkeypatch.setattr(batches, "outliers", lambda rows: [{"seconds": 100}])
    with pytest.raises(RuntimeError, match="Three consecutive"):
        batches.run_map(tmp_path, cfg, plan, lambda *_: None)
    assert len(list((tmp_path / "rejected").glob("*.json"))) == 3
    assert not (tmp_path / "completed").exists()
