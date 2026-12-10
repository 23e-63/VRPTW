"""[@Hub-LTXdev 维护] 统一求解器协议与轨迹回调签名。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from vrptw.core.schema import Instance, SolveResult, TracePoint

TraceCallback = Callable[[TracePoint], None]


class Solver(Protocol):
    """四个算法共同遵守的轻量求解器协议。"""

    algorithm_name: str

    def solve(
        self,
        instance: Instance,
        budget_sec: float,
        seed: int,
        config: dict[str, Any],
        trace_callback: TraceCallback | None = None,
        start_time: float | None = None,
    ) -> SolveResult:
        """在指定墙钟预算与随机种子下求解 VRPTW 实例。"""
        ...
