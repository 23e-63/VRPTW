"""求解器注册表。

各求解器包通过 @register_solver("<name>") 自注册，避免多人并行开发时争改 runner.py。
"""

from __future__ import annotations

from collections.abc import Callable
from importlib import import_module
from typing import TypeVar

from vrptw.solvers.base import Solver

SolverFactory = Callable[[], Solver]
SolverFactoryT = TypeVar("SolverFactoryT", bound=SolverFactory)

_SOLVER_REGISTRY: dict[str, SolverFactory] = {}
_BUILTIN_MODULES = (
    "vrptw.solvers.exact.integer_routes",
    "vrptw.solvers.exact.cp_sat",
    "vrptw.solvers.heuristic.greedy_ls",
    "vrptw.solvers.aco.aco_solver",
    "vrptw.solvers.lns.lns_solver",
)
_BUILTINS_LOADED = False


def register_solver(name: str) -> Callable[[SolverFactoryT], SolverFactoryT]:
    """类装饰器：将求解器类注册到全局求解器表。"""

    def decorator(solver_cls: SolverFactoryT) -> SolverFactoryT:
        if name in _SOLVER_REGISTRY and _SOLVER_REGISTRY[name] is not solver_cls:
            raise ValueError(f"Solver '{name}' is already registered by {_SOLVER_REGISTRY[name]}.")
        _SOLVER_REGISTRY[name] = solver_cls
        return solver_cls

    return decorator


def ensure_builtin_solvers_loaded() -> None:
    """按需导入内置求解器模块，触发其自注册。"""
    global _BUILTINS_LOADED
    if _BUILTINS_LOADED:
        return
    for module_name in _BUILTIN_MODULES:
        import_module(module_name)
    _BUILTINS_LOADED = True


def get_solver(name: str) -> Solver:
    """按注册名实例化求解器。"""
    ensure_builtin_solvers_loaded()
    if name not in _SOLVER_REGISTRY:
        available = ", ".join(sorted(_SOLVER_REGISTRY))
        raise KeyError(f"Unknown solver '{name}'. Available solvers: [{available}]")
    return _SOLVER_REGISTRY[name]()


def list_solvers() -> list[str]:
    """返回当前所有已注册的求解器名称（按字典序）。"""
    ensure_builtin_solvers_loaded()
    return sorted(_SOLVER_REGISTRY)
