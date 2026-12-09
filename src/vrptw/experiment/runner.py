"""批跑调度引擎、统一单调时钟计时与自动独立校验。

求解器通过 vrptw.solvers.registry 动态获取，不在此硬编码具体算法导入。
计时与落盘约束（严格遵守 docs/interface_spec.md）：
- 计入 solve_time_sec：求解器调用（含算法专属初解构造与 CP-SAT 建模）；
- 不计入 solve_time_sec：数据读取、矩阵预计算、独立校验器复检与日志落盘；
- 拒绝向已存在的 batch_dir 追加写入，成功完成后返回新创建的 batch_dir 路径。
"""

from __future__ import annotations

from pathlib import Path

from vrptw.solvers.registry import get_solver, list_solvers


def run_experiment_batch(config_path: str | Path, batch_id: str | None = None) -> Path:
    """加载实验 YAML 配置，批量执行求解、自动调用 core.validator 校验并落盘批次产物。"""
    _ = (get_solver, list_solvers)
    raise NotImplementedError("TODO: 实现批跑主循环、单调时钟计时与独立校验接入。")
