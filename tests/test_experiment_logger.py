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


def test_batch_logger_writes_run_meta_and_links_run_id() -> None:
    pytest.skip(
        "TODO: 验证 BatchLogger 写出 run_meta.json，且 traces.jsonl 中每条记录的 "
        "run_id 均可在 runs.jsonl 追溯。"
    )


def test_trace_timestamps_are_monotonically_non_decreasing() -> None:
    pytest.skip("TODO: 验证同一 run_id 的轨迹点 elapsed_sec 严格单调不减，乱序写入时报错。")
