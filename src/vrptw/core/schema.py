"""[契约 PR] 统一数据结构与枚举定义。

所有求解器、数据加载器、批跑器和独立校验器共享本文件中的数据结构。
修改前需按 docs/division_of_labor.md 经对应负责人审核。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

# 求解器内部使用的可变单条路线（客户内部索引 1..n，不含首尾仓库 0）
Route = list[int]
# 快照与轨迹中使用的不可变冻结路线集合，防止原地修改污染历史快照
FrozenRoutes = tuple[tuple[int, ...], ...]


def freeze_routes(routes: Sequence[Sequence[int]]) -> FrozenRoutes:
    """深拷贝并将嵌套路线冻结为不可变元组，避免后续原地修改污染快照。"""
    return tuple(tuple(route) for route in routes)


class SolveStatus(StrEnum):
    """求解状态（严格区分已证最优与仅可行解）。"""

    OPTIMAL = "OPTIMAL"
    FEASIBLE = "FEASIBLE"
    INFEASIBLE = "INFEASIBLE"
    UNKNOWN = "UNKNOWN"


class StopReason(StrEnum):
    """停止原因。"""

    PROVEN_OPTIMAL = "PROVEN_OPTIMAL"
    PROVEN_INFEASIBLE = "PROVEN_INFEASIBLE"
    TIME_LIMIT = "TIME_LIMIT"
    ITER_LIMIT = "ITER_LIMIT"
    RESOURCE_LIMIT = "RESOURCE_LIMIT"
    LOCAL_OPTIMUM = "LOCAL_OPTIMUM"
    INIT_FAILED = "INIT_FAILED"
    ERROR = "ERROR"


@dataclass(frozen=True)
class QuantizationSpec:
    """统一数值量化口径（距离/时间缩放与取整）。"""

    scale_factor: int = 1
    rounding_mode: str = "round_half_up"  # "round_half_up" | "truncate" | "round" | "floor"
    travel_time_equals_distance: bool = True


@dataclass(frozen=True)
class Customer:
    """节点信息（index=0 表示仓库，1..n 表示客户）。"""

    index: int
    raw_id: int
    x: float
    y: float
    demand: int
    ready_time_int: int
    due_date_int: int
    service_time_int: int


@dataclass(frozen=True)
class Instance:
    """只读 VRPTW 算例对象（含已统一量化的整数距离/时间矩阵）。

    Note:
        `scale` 表示客户规模档位（10 / 25 / 50 / 100），
        距离换算因子统一保存在 `quantization.scale_factor`。
    """

    instance_id: str
    scale: int
    max_vehicles: int
    vehicle_capacity: int
    quantization: QuantizationSpec
    nodes: tuple[Customer, ...]  # nodes[0] 为仓库，nodes[1..n] 为客户
    distance_matrix_int: tuple[tuple[int, ...], ...]  # (n+1) x (n+1) 量化整数矩阵
    source_sha256: str = ""

    @property
    def num_customers(self) -> int:
        return len(self.nodes) - 1

    @property
    def depot(self) -> Customer:
        return self.nodes[0]


@dataclass(frozen=True)
class StageSnapshot:
    """阶段快照（例如进入局部搜索前的纯插入初解快照；路线自动深拷贝冻结）。"""

    stage_name: str
    routes: FrozenRoutes
    objective_int: int
    total_distance: float
    num_vehicles: int
    elapsed_sec: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "routes", freeze_routes(self.routes))


@dataclass(frozen=True)
class TracePoint:
    """最优解随时间改善轨迹点（用于 anytime 日志与收敛曲线；路线自动深拷贝冻结）。"""

    elapsed_sec: float
    iteration: int
    objective_int: int
    total_distance: float
    num_vehicles: int
    routes: FrozenRoutes | None = None
    event: str = "improvement"  # "first_feasible" | "improvement" | "final"

    def __post_init__(self) -> None:
        if self.routes is not None:
            object.__setattr__(self, "routes", freeze_routes(self.routes))


@dataclass(frozen=True)
class ValidationReport:
    """独立路线校验器输出的核验报告。"""

    is_feasible: bool
    recomputed_objective_int: int | None
    recomputed_distance: float | None
    num_vehicles: int
    violations: list[str] = field(default_factory=list)
    objective_matches_reported: bool | None = None


@dataclass
class SolveResult:
    """统一求解返回结果。"""

    algorithm: str
    variant: str
    status: SolveStatus
    stop_reason: StopReason
    routes: list[Route] | None
    objective_int: int | None
    total_distance: float | None
    num_vehicles: int | None
    solve_time_sec: float
    best_bound_int: int | None = None
    best_bound: float | None = None
    iterations: int | None = None
    stage_snapshots: dict[str, StageSnapshot] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
