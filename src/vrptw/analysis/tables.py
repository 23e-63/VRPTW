"""主实验与对照实验结果汇总表生成模块（含可行率、有效配对样本数与最优界 Gap）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def summarize_batch_tables(
    batch_dir: str | Path,
    output_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    """按规模、算法与变体汇总 runs.jsonl，输出均值/中位数/可行率/配对有效样本数与最优界信息。"""
    raise NotImplementedError("TODO: 实现 runs.jsonl 统计汇总与表格导出。")
