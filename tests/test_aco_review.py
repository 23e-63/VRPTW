"""Regression cases for the published study and its read-only replay."""

from hashlib import sha256
from pathlib import Path

import pytest

from vrptw.experiment import aco_evidence as evidence
from vrptw.experiment import aco_tuning as tuning
from vrptw.experiment.aco_trace import validate_traces
from vrptw.solvers.aco import ACOSolver


def test_windows_source_and_clean_checkout_lock(tmp_path):
    original = (evidence.TUNING / "aco_lock.json").read_bytes()
    path = tmp_path / "lock.json"
    assert b"\r\n" in original
    for data in (original, original.replace(b"\r\n", b"\n")):
        path.write_bytes(data)
        lock = tuning.locked(path)
        assert "\\" in lock["study"]
        assert lock["decision"]["selected"] == "mmas_a10_b20_g00_r01"


@pytest.mark.parametrize("field", ["ranking", "frequency", "params", "batches", "study_hash"])
def test_altered_real_lock_is_rejected(tmp_path, field):
    lock = tuning.read(tuning.LOCK)
    ranking = lock["ranking"]
    if field == "ranking":
        ranking[0], ranking[1] = ranking[1], ranking[0]
    elif field == "frequency":
        lock["decision"]["frequency"] = ranking[0]["frequency"] = 0.9999
    elif field == "params":
        lock["params"]["evaporation_rate"] = 0.2
    elif field == "batches":
        lock["batches"].pop()
    else:
        lock["study_hash"] = "f" * 64
    path = tmp_path / "altered.json"
    tuning.save(path, lock)
    with pytest.raises(ValueError, match="Frozen"):
        tuning.locked(path)


def test_missing_or_rewritten_evidence(tmp_path, monkeypatch):
    batch = tmp_path / "runs.jsonl"
    manifest = tmp_path / "manifest.json"
    batch.write_bytes(b"accepted")
    tuning.save(manifest, {"files": {batch.name: sha256(batch.read_bytes()).hexdigest()}})
    monkeypatch.setitem(evidence.RELEASE, tmp_path, sha256(manifest.read_bytes()).hexdigest())
    evidence.check_release(tmp_path)
    batch.unlink()
    with pytest.raises(ValueError, match="evidence mismatch"):
        evidence.check_release(tmp_path)
    batch.write_bytes(b"altered")
    with pytest.raises(ValueError, match="evidence mismatch"):
        evidence.check_release(tmp_path)
    manifest.unlink()
    tuning.save(manifest, {"files": {batch.name: sha256(batch.read_bytes()).hexdigest()}})
    with pytest.raises(ValueError, match="manifest mismatch"):
        evidence.check_release(tmp_path)


@pytest.fixture
def partial_round():
    row = dict(
        run_id="id",
        variant="ib",
        iterations=1,
        stop_reason="TIME_LIMIT",
        status="FEASIBLE",
        routes=[[2, 1]],
        objective_int=306,
        solve_time_sec=1.01,
        budget_sec=1.0,
        metadata=dict(attempts=11, failures=0, interrupted=0, first_feasible_sec=0.1, best_sec=0.6),
    )
    trace = [
        dict(run_id="id", iteration=1, event="first_feasible", elapsed_sec=0.1, objective_int=352),
        dict(
            run_id="id",
            iteration=2,
            event="improvement",
            elapsed_sec=0.6,
            objective_int=306,
            routes=[[1, 2]],
        ),
    ]
    return row, trace


def test_partial_round_and_tied_route_allowed(partial_round):
    row, trace = partial_round
    validate_traces([row], trace, {"ib": 10})
    row.update(status="UNKNOWN", routes=None, objective_int=None)
    row["metadata"].update(first_feasible_sec=None, best_sec=None, failures=11)
    validate_traces([row], [], {"ib": 10})
    with pytest.raises(ValueError, match="unsolved"):
        validate_traces([row], trace, {"ib": 10})


@pytest.mark.parametrize(
    "error",
    ["missing", "first", "best", "event", "reversed", "late", "nan", "cost", "round", "objective"],
)
def test_trace_consistency(partial_round, error):
    row, trace = partial_round
    md = row["metadata"]
    if error == "missing":
        trace.pop(0)
        md["first_feasible_sec"] = md["best_sec"]
    elif error == "first":
        md["first_feasible_sec"] = 0.2
    elif error == "best":
        md["best_sec"] = 0.7
    elif error == "event":
        trace[1]["event"] = "first_feasible"
    elif error == "reversed":
        trace[0]["elapsed_sec"] = md["first_feasible_sec"] = 0.8
    elif error == "late":
        trace[1]["elapsed_sec"] = md["best_sec"] = 1.005
    elif error == "nan":
        trace[0]["elapsed_sec"] = md["first_feasible_sec"] = float("nan")
    elif error == "cost":
        trace[0]["objective_int"] = 306
    elif error == "round":
        trace[1]["iteration"] = 3
    else:
        row["objective_int"] = 305
    with pytest.raises(ValueError):
        validate_traces([row], trace, {"ib": 10})


def test_reproduce_without_solving_or_changing_publication(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts import verify_aco_results as replay

    def forbidden(*args, **kwargs):
        pytest.fail("A replay must never call the solver")

    monkeypatch.setattr(ACOSolver, "solve", forbidden)
    monkeypatch.setattr(replay, "OUT", tmp_path)
    monkeypatch.setattr("sys.argv", ["verify_aco_results", "--reproduce"])
    replay.main()
    result = tuning.read(tmp_path / "verification.json")
    assert (result["batches"], result["runs"], result["trace_points"]) == (310, 10830, 147087)
    assert len(list(tmp_path.rglob("*.csv"))) == 34
    commands = {
        tuning.read(tmp_path / study / "figures/sources.json")["command"]
        for study in ("tuning", "validation", "ablation")
    }
    assert commands == {"python -m scripts.verify_aco_results --reproduce"}
    for extension in ("png", "pdf"):
        plots = list(tmp_path.glob(f"*/figures/*.{extension}"))
        assert len(plots) == 12 and all(p.stat().st_size for p in plots)
    if result["paper_font"]:
        assert len(list((tmp_path / "figures").glob("*.pdf"))) == 7
    for root in evidence.RELEASE:
        evidence.check_release(root)
