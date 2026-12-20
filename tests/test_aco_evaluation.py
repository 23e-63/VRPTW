"""Smoke tests on the tune split only."""

import pytest


@pytest.fixture
def evaluator(repo_root, monkeypatch):
    monkeypatch.syspath_prepend(str(repo_root))
    from scripts import run_aco_evaluation

    return run_aco_evaluation


def test_three_arms_and_replay(evaluator, tmp_path):
    e = evaluator
    a = e.aco
    path, i = a.inputs(e.DATA, [25], [], split="tune")[0]
    kind = "ablation"
    cfg = a.read(e.CONFIG)
    groups = e.variants(a.locked(a.LOCK), kind, cfg[kind])
    assert list(groups) == ["fixed", "ib", "mmas"]
    assert not groups["fixed"]["update_pheromone"]
    assert groups["mmas"]["strategy"] == "mmas"
    plan = dict(
        a.fingerprint(),
        config=cfg,
        groups={kind: groups},
        dataset=a.sha256(e.DATA),
        maps={i.instance_id: dict(scale=25, sha256=a.sha256(path))},
        optima={},
    )
    jobs = list(e.schedule(plan, kind, tmp_path, "tune"))
    assert jobs == list(e.schedule(plan, kind, tmp_path, "tune"))
    folder = tmp_path / kind
    batch, rows = e.b.run_map(folder, jobs[0][1], plan, lambda *_: None)
    assert len(rows) == 15
    assert all(r["iterations"] == 200 and r["metadata"]["attempts"] == 2000 for r in rows)
    manifest = e.provenance(tmp_path, plan)
    assert manifest[kind]["accepted"][i.instance_id]["batch"] == batch.name
    assert not manifest[kind]["interrupted"]


def test_audit_only_never_solves(evaluator, tmp_path, monkeypatch):
    e = evaluator
    monkeypatch.setattr(e.b, "run_experiment_batch", lambda *_: pytest.fail("unexpected solve"))
    with pytest.raises(ValueError, match="incomplete"):
        e.inspect_stage(tmp_path, dict(maps={"M": {}}), "validation", True)


def test_single_writer(evaluator, tmp_path):
    with evaluator.b.writer(tmp_path, False):
        with pytest.raises(OSError), evaluator.b.writer(tmp_path, False):
            pytest.fail("concurrent writer")
