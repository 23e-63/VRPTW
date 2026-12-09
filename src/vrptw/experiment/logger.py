"""批次结构化落盘模块。

在 results/<batch_id>/ 下写出：
- run_meta.json：展开后的实验配置、git commit、环境版本、硬件、线程数与 dataset.yaml 校验和；
- runs.jsonl：单次运行记录（含阶段快照校验结论与最终独立校验报告）；
- traces.jsonl：按 run_id 关联的 anytime 最优解轨迹（保证时间戳单调不减，含路线快照）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class BatchLogger:
    """面向单次实验批次的结构化日志写入器。"""

    def __init__(self, batch_dir: str | Path) -> None:
        self.batch_dir = Path(batch_dir)
        self.run_meta_path = self.batch_dir / "run_meta.json"
        self.runs_path = self.batch_dir / "runs.jsonl"
        self.traces_path = self.batch_dir / "traces.jsonl"
        self.figures_dir = self.batch_dir / "figures"

    def write_run_meta(self, meta_data: dict[str, Any]) -> None:
        """收集环境/Git 元信息并写入 run_meta.json。"""
        raise NotImplementedError("TODO: 收集环境/Git 元信息并写入 run_meta.json。")

    def append_run(self, run_record: dict[str, Any]) -> None:
        """追加写入单次运行记录到 runs.jsonl。"""
        raise NotImplementedError("TODO: 追加写入单次运行记录到 runs.jsonl。")

    def append_trace(self, trace_record: dict[str, Any]) -> None:
        """追加写入改善轨迹记录到 traces.jsonl（需校验时间戳单调不减）。"""
        raise NotImplementedError("TODO: 追加写入改善轨迹记录到 traces.jsonl。")
