"""基于 traces.jsonl 绘制最优解随时间收敛曲线及导出定稿图模块。"""

from __future__ import annotations

from pathlib import Path


def plot_convergence_curves(
    batch_dir: str | Path,
    output_dir: str | Path | None = None,
) -> list[Path]:
    """读取 traces.jsonl 绘制收敛曲线并默认保存至 <batch_dir>/figures/。

    Note:
        仅在函数内部按需导入 matplotlib，确保核心求解路径不强依赖绘图库。
    """
    raise NotImplementedError("TODO: 按规模/算法/变体绘制 anytime 收敛曲线并记录 batch_id 来源。")
