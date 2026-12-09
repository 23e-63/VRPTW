"""大邻域搜索（LNS）包。"""

from vrptw.solvers.lns.destroy import remove_high_distance, remove_random
from vrptw.solvers.lns.lns_solver import LNSSolver
from vrptw.solvers.lns.repair import repair_most_constrained_first

__all__ = [
    "LNSSolver",
    "remove_high_distance",
    "remove_random",
    "repair_most_constrained_first",
]
