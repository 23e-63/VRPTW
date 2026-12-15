"""快照不可变性、批次日志（run_meta.json / runs.jsonl / traces.jsonl）与单调时间戳测试。"""

from __future__ import annotations

import pytest

from vrptw.core.schema import StageSnapshot, TracePoint, freeze_routes


def test_stage_snapshot_and_trace_point_freeze_routes_deeply() -> None:
    """修改原始可变路线后，已保存的 StageSnapshot 与 TracePoint 绝不被污染。"""
    mutable_routes = [[1, 3], [2, 4]]
    snap = StageSnapshot(
        stage_name="initial",
        routes=freeze_routes(mutable_routes),
        objective_int=100,
        total_distance=10.0,
        num_vehicles=2,
        elapsed_sec=0.01,
    )
    trace = TracePoint(
        elapsed_sec=0.01,
        iteration=0,
        objective_int=100,
        total_distance=10.0,
        num_vehicles=2,
        routes=freeze_routes(mutable_routes),
        event="first_feasible",
    )

    # 原地修改求解器内部路线
    mutable_routes[0].append(99)
    mutable_routes.append([5])

    assert snap.routes == ((1, 3), (2, 4))
    assert trace.routes == ((1, 3), (2, 4))


def test_batch_logger_writes_run_meta_and_links_run_id(tmp_path, regression_data):
    import json
    from pathlib import Path

    import yaml

    from vrptw.experiment.audit import validate_batch_dir
    from vrptw.experiment.exact_verification import verify_exact

    cfg = yaml.safe_load(Path("configs/main_benchmark.yaml").read_text())
    cfg.update(
        output_root=str(tmp_path),
        scales=[10],
        instances=["SYNTH10"],
        dataset_config=str(regression_data),
    )
    path = tmp_path / "test.yaml"
    path.write_text(yaml.safe_dump(cfg))
    batch, rows = verify_exact(path, "smoke")
    assert len(rows) == 1 and rows[0].passed
    assert validate_batch_dir(batch).passed
    assert (batch / "run_meta.json").is_file()
    assert (batch / "exact_check.csv").is_file()
    with pytest.raises(FileExistsError):
        verify_exact(path, "smoke")
    trace = batch / "traces.jsonl"
    logs = list(map(json.loads, trace.read_text().splitlines()))
    assert {x["run_id"] for x in logs} == {
        json.loads(line)["run_id"] for line in (batch / "runs.jsonl").read_text().splitlines()
    }
    logs[0]["objective_int"] += 1
    trace.write_text("".join(json.dumps(x) + "\n" for x in logs))
    assert not validate_batch_dir(batch).passed


def test_trace_timestamps_are_monotonically_non_decreasing(tmp_path):
    from vrptw.experiment.logger import BatchLogger

    log = BatchLogger(tmp_path / "batch")
    log.append_trace(dict(run_id="a", elapsed_sec=1))
    with pytest.raises(ValueError):
        log.append_trace(dict(run_id="a", elapsed_sec=0))
