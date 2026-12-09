"""n=10 精确解一致性核验编排（供 vrptw-verify-exact-n10 CLI 与 tests/test_exact_n10.py 共用）。

放在 experiment/ 层而非 solvers/exact/，以严格守住 solvers 层不依赖 core.validator 的边界。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from vrptw.core.schema import Instance, SolveStatus


@dataclass(frozen=True)
class ExactVerificationRow:
    """单个 n=10 算例的 CP-SAT vs DP 核验摘要。"""

    instance_id: str
    cpsat_objective_int: int | None
    dp_objective_int: int | None
    cpsat_status: SolveStatus
    dp_status: SolveStatus
    cpsat_valid: bool
    dp_valid: bool
    objectives_match: bool

    @property
    def passed(self) -> bool:
        """只有两边均证最优、两边路线独立校验通过且整数目标完全一致时才算通过。"""
        return (
            self.cpsat_status == SolveStatus.OPTIMAL
            and self.dp_status == SolveStatus.OPTIMAL
            and self.cpsat_valid
            and self.dp_valid
            and self.objectives_match
        )


def verify_cpsat_vs_dp10(
    instance: Instance,
    budget_sec: float = 60.0,
    seed: int = 42,
) -> ExactVerificationRow:
    """在单个 n <= 10 实例上同时运行 CP-SAT（零 gap）与 DP，独立校验两边路线并比对目标值。"""
    raise NotImplementedError(
        "TODO: 实现 CP-SAT 与 dp_10 同口径求解、双边 validator 复算与最优值比对。"
    )


def verify_dataset_n10(
    dataset_config_path: str | Path,
    output_csv_path: str | Path | None = None,
    budget_sec: float = 60.0,
) -> list[ExactVerificationRow]:
    """批量核验 data/dataset.yaml 中登记的全部 n=10 算例并可选输出核验表。"""
    raise NotImplementedError("TODO: 批量读取 n=10 预处理算例并调用 verify_cpsat_vs_dp10。")
