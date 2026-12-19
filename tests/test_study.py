"""Tests of ordering, immutable records, proof replay and restart isolation."""

import copy
import json
import random
from collections import Counter

import pytest

from vrptw.experiment.study import (
    blocks,
    check_pair,
    check_recovery,
    expected,
    save_batch,
    solve_block,
    store,
)
from vrptw.experiment.study_plan import (
    CHECK,
    LOCK,
    MAIN,
    PARTS,
    SCHEDULE,
    csv_bytes,
    plan,
)
from vrptw.experiment.study_review import audit_observation, enumerate_small, fixed_model_cost


def test_order_and_budget():
    config, order = plan()
    if LOCK.exists():
        stored = json.loads(LOCK.read_text())
        # CI verifies the original source hashes in the archived exact-study checkout.
        historical = {"source_sha256", "versions"}
        assert {k: v for k, v in config.items() if k not in historical} == {
            k: v for k, v in stored.items() if k not in historical
        }
        assert csv_bytes(order) == SCHEDULE.read_bytes()
    assert config["threads"] == 1 and config["maximum_solver_seconds"] == 34800
    assert len(order) == len({(r["instance_id"], r["algorithm"]) for r in order}) == 288
    for part, k, seed in zip(PARTS, (50, 80, 14), (142, 42, 242), strict=True):
        pairs = blocks(order, part)
        assert len(pairs) == k
        names = [b[0]["instance_id"] for b in pairs]
        comparator = sorted(names)
        rng = random.Random(7301)
        rng.shuffle(comparator)
        assert names == comparator
        for pair in pairs:
            sequence = sorted([(r["algorithm"], r["variant"], r["seed"]) for r in pair])
            rng.shuffle(sequence)
            assert sequence == [(r["algorithm"], r["variant"], seed) for r in pair]
            assert {r["position"] for r in pair} == {1, 2}
    assert Counter(r["scale"] for r in order if r["split"] == "test") == dict.fromkeys(
        (10, 25, 50, 100), 40
    )


def test_atomic_recovery_and_tamper_alarm(tmp_path, grouped, monkeypatch):
    x = grouped(6)
    config, _ = plan()
    specs = [
        dict(
            algorithm=alg,
            instance_id=x.instance_id,
            block=1,
            position=i + 1,
            scale=6,
            variant=config["solvers"][alg]["variant"],
            input_sha256="synthetic",
            seed=42,
            split="explore",
            budget_sec=5,
        )
        for i, alg in enumerate([CHECK, MAIN])
    ]
    bad = tmp_path / "try-001"
    store(bad / "start.json", b"{}")
    store(bad / "1.json", b"{}")
    with pytest.raises(ValueError, match="Refuse"):
        store(bad / "start.json", b"xxx")
    record = solve_block(x, tmp_path, specs, config)
    assert record["attempt"] == "try-002" and record["interrupted"] == ["try-001"]
    assert record["review"]["proof"] == "dual"
    assert record["review"]["exhaustive"]["routes"] > 0
    assert record["review"]["fixed_arc_costs"] == {MAIN: 240, CHECK: 240}
    monkeypatch.setattr("vrptw.experiment.study.observe", lambda *_: pytest.fail("Rerun"))
    assert solve_block(x, tmp_path, specs, config) == record
    (tmp_path / "complete.json").unlink()
    assert solve_block(x, tmp_path, specs, config) == record
    altered = copy.deepcopy(record)
    altered["runs"][0]["seed"] = 43
    with pytest.raises(ValueError):
        check_pair(x, altered, specs, config, prove=False)
    with pytest.raises(ValueError):
        expected(record["runs"], specs[::-1], config)
    with pytest.raises(ValueError):
        audit_observation(x, record["runs"][0], [])
    with pytest.raises(ValueError, match="refutes"):
        enumerate_small(x, record["runs"][1]["metadata"]["proof_data"], 241)
    for _ in range(2):
        save_batch(tmp_path / "output", [record])
    raw = json.loads((tmp_path / "output" / "reviews.jsonl").read_text())
    assert raw["upper"] == raw["lower"] == 240
    recovery = json.loads((tmp_path / "output" / "recovery.json").read_text())
    check_recovery(recovery, [specs])
    for bad_records in (
        [],
        [dict(recovery[0], interrupted=[])],
        [dict(recovery[0], attempt="try-003")],
    ):
        with pytest.raises(ValueError, match="recovery"):
            check_recovery(bad_records, [specs])
    with pytest.raises(ValueError):
        fixed_model_cost(x, [[1, 2, 3, 4, 5, 6]], 42)
