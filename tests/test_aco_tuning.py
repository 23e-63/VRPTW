from collections import Counter

import numpy as np
import pytest

from vrptw.analysis.aco_statistics import compare
from vrptw.experiment.aco_tuning import (
    SEARCH,
    batches,
    expand,
    freeze,
    plan,
    promote,
    read,
    study,
)


def test_plan_and_quotas():
    spec = read(SEARCH)
    info = plan(spec)
    assert (len(info["maps"]), info["runs"], info["seconds"]) == (50, 9150, 67800)
    candidates, baseline = expand(spec)
    order = [{"variant": n} for n in reversed(sorted(candidates))]
    names = promote(order, candidates, baseline, 12, True)
    assert Counter(candidates[k]["strategy"] for k in names) == {
        "ib_aco": 4,
        "gb_aco": 4,
        "mmas": 4,
    }
    finalists = promote(
        [row for row in order if row["variant"] in names], candidates, baseline, 5, False
    )
    assert baseline in finalists and len(finalists) == 5
    assert len({candidates[k]["strategy"] for k in finalists}) == 3
    with pytest.raises(ValueError):
        expand(dict(spec, split="test"))


def test_audited_resume_and_no_smoke_freeze(tmp_path):
    spec = read(SEARCH)
    spec["instances"] = [next(iter(plan(spec)["maps"]))]
    for s in spec["stages"]:
        s.update(budget_sec=0.004)
    root = tmp_path / "study"
    study(root, spec, through=1)
    assert len(batches(root / "stage_1")) == 1
    result = study(root, read(root / "study_config.json"))
    assert study(root, spec, replay=True) == result
    assert len(list((root / "stage_1" / "batches").iterdir())) == 1
    with pytest.raises(ValueError, match="protocol"):
        freeze(root, tmp_path / "lock.json")
    batch = batches(root / "stage_3")[0]
    (batch / "runs.jsonl").write_text("")
    with pytest.raises(ValueError):
        study(root, spec, replay=True)


def test_validation_uses_strata():
    sizes = [s for s in [10, 25, 50, 100] for _ in range(20)]
    x = np.tile(np.array([[10.0, 10.0, 10.0], [9.0, 9.0, 9.0]]), (80, 1, 1))
    result = compare(x, sizes, reps=200)
    assert len(result) == 5 and result[-1]["gain_pct"] == 10
    assert result[-1]["improvement_supported"]
    x[0, 1, 0] = np.nan
    result = compare(x, sizes, reps=200)
    assert not result[-1]["improvement_supported"]
    assert result[-1]["pairs"] == 239 and result[-1]["losses"] == 1
    assert compare(x[:, :1], sizes) == []
