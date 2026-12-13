"""C1 label pricing. Compile once per process in a private temporary directory."""

import os
import subprocess
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory

from vrptw.core.schema import Instance

SCALE = 1000
Pool = dict[int, tuple[int, list[int]]]


class SearchLimit(Exception):
    """A resource limit cannot certify infeasibility or optimality."""


@cache
def build_pricer() -> TemporaryDirectory[str]:
    tmp = TemporaryDirectory(prefix="vrptw-pricer-")
    source = Path(__file__).with_name("routes.cpp")
    subprocess.run(
        [
            os.environ.get("CXX", "c++"),
            "-std=c++17",
            "-O3",
            str(source),
            "-o",
            str(Path(tmp.name) / "routes"),
        ],
        check=True,
        timeout=90,
    )
    return tmp


def price(
    inst: Instance,
    prices: list[int],
    bonus: int,
    cutoff: int,
    mode: int,
    timeout: float,
    groups: list[list[int]] | None = None,
) -> Pool:
    """Mode 0 seeds, 1 separating columns, 2 exhaustive threshold enumeration."""
    n = inst.num_customers
    customers = inst.nodes[1:]
    if mode not in (0, 1, 2) or (mode == 0 and not groups):
        raise ValueError("Bad pricing mode or missing seed groups")
    if len(inst.distance_matrix_int) != n + 1 or any(
        len(row) != n + 1 for row in inst.distance_matrix_int
    ):
        raise ValueError("Bad distance matrix dimensions")
    if not (
        10 <= n <= 100
        and inst.vehicle_capacity == 200
        and inst.depot.ready_time_int == 0
        and inst.depot.due_date_int == 1236
        and all(
            c.service_time_int == 90
            and 0 < c.demand <= 200
            and c.demand % 10 == 0
            and 0 <= c.ready_time_int <= c.due_date_int < 100000
            for c in customers
        )
        and all(0 <= v <= 10000 for row in inst.distance_matrix_int for v in row)
    ):
        raise ValueError("Native label pricing requires Solomon C1 capacity, horizon and services")
    lines = [[1236, 200, mode, bonus, cutoff, n]]
    lines.extend(
        [c.ready_time_int, c.due_date_int, c.service_time_int, c.demand, p]
        for c, p in zip(customers, prices, strict=True)
    )
    lines.extend(map(list, inst.distance_matrix_int))
    if groups:
        lines.append([len(groups)])
        lines.extend([len(g), *g] for g in groups)
    text = "".join(" ".join(map(str, row)) + "\n" for row in lines)
    proc = subprocess.run(
        [Path(build_pricer().name) / "routes"],
        input=text,
        text=True,
        capture_output=True,
        timeout=timeout,
    )
    if proc.returncode == 3:
        raise SearchLimit(proc.stderr.strip())
    proc.check_returncode()
    count, *values = proc.stdout.splitlines()
    pool: Pool = {}
    for line in values:
        hi, lo, cost, *route = map(int, line.split())
        mask = hi << 64 | lo
        if mask != sum(1 << (i - 1) for i in route) or not route or mask >= 1 << n:
            raise RuntimeError("Invalid route mask")
        pool[mask] = cost, route
    if len(pool) != int(count):
        raise RuntimeError("Incomplete pricing output")
    return pool
