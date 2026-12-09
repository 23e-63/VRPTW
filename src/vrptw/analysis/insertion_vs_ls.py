"""从主实验 runs.jsonl 直接提取纯插入 vs 插入+局部搜索对照结果。"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def extract_insertion_vs_ls(
    batch_dir: str | Path,
    output_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """读取主实验 runs.jsonl 中 heuristic 的 initial 阶段快照与最终结果，计算距离/车数/耗时对比。"""
    raise NotImplementedError("TODO: 实现纯插入与 +LS 阶段对比提取并可选保存 CSV/Markdown。")
