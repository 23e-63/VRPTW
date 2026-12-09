"""离线批次独立复核模块（仅调用 core.validator 与 core.data_loader，不依赖任何 solver）。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class BatchAuditSummary:
    """批次离线复核统计摘要（严格区分限时无解/已证不可行与提交非法路线/错误目标值）。"""

    batch_dir: Path
    total_runs: int
    feasible_runs: int
    unsolved_or_infeasible_runs: int
    invalid_runs: int
    trace_points_checked: int
    invalid_trace_points: int

    @property
    def passed(self) -> bool:
        """当且仅当不存在非法路线/目标不符的运行记录或轨迹点时通过审计。"""
        return self.total_runs > 0 and self.invalid_runs == 0 and self.invalid_trace_points == 0


def validate_batch_dir(batch_dir: str | Path) -> BatchAuditSummary:
    """读取批次目录的 run_meta.json、runs.jsonl（含阶段快照）与 traces.jsonl，独立逐条复核路线。"""
    raise NotImplementedError("TODO: 实现批次产物离线独立校验逻辑。")
