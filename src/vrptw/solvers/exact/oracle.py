"""Integer proof boundary. Only Python integers and checked int32/int64 buffers cross it."""

from __future__ import annotations

import ctypes
import subprocess
import tempfile
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from time import perf_counter

import numpy as np

from vrptw.core.schema import Instance

D = 100_000
FLAGS = ["-std=c++17", "-O3", "-fPIC", "-shared", "-Wall", "-Wextra", "-Werror"]
PathCost = tuple[int, tuple[int, ...]]
Triple = tuple[int, int, int]
Callback = ctypes.CFUNCTYPE(None, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_int))


@cache
def load_native():
    """Compile once per process, outside the measured region. No binary is trusted from disk."""
    here = Path(__file__).resolve().parent
    sources = [
        str(here / file)
        for file in ("pricing_kernel.cpp", "cover_kernel.cpp", "improve_kernel.cpp")
    ]
    with tempfile.TemporaryDirectory() as folder:
        lib = str(Path(folder) / "exact.so")
        subprocess.run(["c++", *FLAGS, *sources, "-o", lib], check=True)
        native = ctypes.CDLL(lib)
    i, p = ctypes.c_int, ctypes.c_void_p
    native.price.argtypes = [i, p, p, p, i, p, p, i, p, i, i, ctypes.c_double]
    native.price.restype = i
    native.cover.argtypes = [i, i, i, i, p, p, p, i, p, p, i, ctypes.c_double, Callback, p]
    native.cover.restype = i
    native.improve.argtypes = [i, i, p, p, i, i, i, ctypes.c_double, Callback]
    native.improve.restype = i
    return native


@dataclass(frozen=True)
class Prices:
    # p[0] = fleet multiplier, p[1:] = customer prices, fees are nonnegative.
    p: tuple[int, ...]
    fees: tuple[tuple[int, int, int, int], ...] = ()

    def check(self, n: int) -> None:
        if len(self.p) != n + 1 or any(type(p) is not int or abs(p) > 10**11 for p in self.p):
            raise ValueError("Price range")
        if len(self.fees) > 1000 or any(
            not (1 <= a < b < c <= n and 0 <= f <= 10**11)
            or any(type(k) is not int for k in (a, b, c, f))
            for a, b, c, f in self.fees
        ):
            raise ValueError("Triple range")

    def reduced(self, cost: int, route: tuple[int, ...]) -> int:
        return (
            D * cost
            - self.p[0]
            - sum(self.p[j] for j in route)
            + sum(f for a, b, c, f in self.fees if (a in route) + (b in route) + (c in route) >= 2)
        )

    def base(self, least: int, most: int, corrections: tuple[int, ...]) -> int:
        return (
            sum(self.p[1:])
            - sum(cut[-1] for cut in self.fees)
            + self.p[0] * (least if self.p[0] > 0 else most)
            + sum(corrections)
        )


@dataclass
class Pricing:
    routes: list[PathCost]
    corrections: tuple[int, ...]
    complete: bool
    expanded: int


def check_domain(inst: Instance) -> None:
    n = inst.num_customers
    if not 1 <= n <= 100:
        raise ValueError("Expected 1..100 customers")
    if not 0 < inst.vehicle_capacity <= 1_000_000 or inst.depot.due_date_int > 4096:
        raise ValueError("Outside resource limits")
    for i, c in enumerate(inst.nodes):
        for v in (c.ready_time_int, c.due_date_int, c.service_time_int, c.demand):
            if type(v) is not int or not 0 <= v <= 1_000_000:
                raise ValueError("Invalid resource")
        if c.index != i or c.ready_time_int > c.due_date_int or (i and not c.demand):
            raise ValueError("Invalid node")
    d = inst.distance_matrix_int
    if len(d) != n + 1 or any(
        len(row) != n + 1 or any(type(v) is not int or not 0 <= v <= 1_000_000 for v in row)
        for row in d
    ):
        raise ValueError("Invalid distance matrix")
    if inst.depot.demand or inst.depot.service_time_int:
        raise ValueError("Expected zero depot demand and service")


class Oracle:
    """Returns minimum negative reduced-cost columns per first customer or all below a cap."""

    def __init__(self, x: Instance):
        check_domain(x)
        self.n = x.num_customers
        self.walk_limit = (
            x.depot.due_date_int if all(c.service_time_int > 0 for c in x.nodes[1:]) else 0
        )
        self.native = load_native()
        self.data = np.array(
            [
                x.vehicle_capacity,
                *(
                    v
                    for c in x.nodes
                    for v in (c.ready_time_int, c.due_date_int, c.service_time_int, c.demand)
                ),
                *(v for row in x.distance_matrix_int for v in row),
            ],
            dtype=np.int32,
        )

    def search(
        self,
        prices: Prices,
        deadline: float,
        *,
        limits: tuple[int, ...] | None = None,
        per_first: int = 0,
        words: int = 2_000_000,
        relaxed_walks: bool = False,
        compact: bool = False,
    ) -> Pricing:
        n = self.n
        prices.check(n)
        if not 0 <= per_first < 2**30 or not 1 <= words <= 64_000_000:
            raise ValueError("Invalid search limits")
        if limits is not None and (
            len(limits) != n or any(type(v) is not int or abs(v) > 10**15 for v in limits)
        ):
            raise ValueError("Invalid pricing threshold")
        if compact and limits is None:
            raise ValueError("Compact only after threshold enumeration")
        if relaxed_walks and (not self.walk_limit or limits is not None or prices.fees):
            raise ValueError("Walk pricing requires advancing time and no cuts or caps")
        p = np.array(prices.p, dtype=np.int64)
        f = np.array(prices.fees, dtype=np.int64)
        threshold = np.array([0, *(limits or ())], dtype=np.int64)
        length_cap = self.walk_limit if relaxed_walks else n
        out = np.empty(words if limits is not None else (length_cap + 2) * n, dtype=np.int32)
        info = np.zeros(n + 2, dtype=np.int64)
        remain = deadline - perf_counter()
        if remain <= 0:
            raise TimeoutError
        count = self.native.price(
            n,
            self.data.ctypes.data,
            p.ctypes.data,
            f.ctypes.data,
            len(f),
            threshold.ctypes.data,
            out.ctypes.data,
            len(out),
            info.ctypes.data,
            3 if compact else 2 if relaxed_walks else int(limits is not None),
            per_first,
            remain,
        )
        if count == -1:
            raise TimeoutError
        if not 0 <= count <= len(out):
            raise RuntimeError("Integer pricing failed")
        if limits is not None and not info[-1]:
            # There is no valid threshold certificate. Never deserialize the
            # incomplete output, particularly when the deadline has passed.
            return Pricing([], tuple(info[1:-1].tolist()), False, int(info[0]))
        raw = memoryview(out)
        routes: list[PathCost] = []
        k = 0
        while k < count:
            if len(routes) % 2048 == 0 and perf_counter() >= deadline:
                raise TimeoutError
            cost, length = raw[k : k + 2]
            if not 1 <= length <= length_cap or k + 2 + length > count:
                raise RuntimeError("Malformed priced route")
            routes.append((cost, tuple(raw[k + 2 : k + 2 + length])))
            k += length + 2
        return Pricing(routes, tuple(info[1:-1].tolist()), bool(info[-1]), int(info[0]))


def cover_search(
    x: Instance,
    prices: Prices,
    corrections: tuple[int, ...],
    pool: dict[int, PathCost],
    target: int,
    deadline: float,
    update,
):
    """Search a finite set partition. Caller must establish threshold completeness."""
    n = x.num_customers
    prices.check(n)
    if not (
        0 <= target <= 500_000_000
        and len(corrections) == n
        and all(type(v) is int and -(10**15) <= v <= 0 for v in corrections)
    ):
        raise ValueError("Unsafe integer cover boundary")
    cols = list(pool.values())
    masks: list[tuple[int, int, int]] = []
    for m, (cost, path) in pool.items():
        if len(masks) % 2048 == 0 and perf_counter() >= deadline:
            raise TimeoutError
        if not (
            0 < m < 1 << n
            and 0 <= cost <= 101_000_000
            and all(1 <= j <= n for j in path)
            and m == sum(1 << (j - 1) for j in path)
            and len(path) == m.bit_count()
        ):
            raise ValueError("Bad column")
        masks.append((m & ((1 << 64) - 1), m >> 64, cost))
    arrays: list[np.ndarray] = [
        np.array(prices.p, dtype=np.int64),
        np.array(corrections, dtype=np.int64),
        np.array(prices.fees, dtype=np.int64),
        np.array([c.demand for c in x.nodes[1:]], dtype=np.int32),
        np.array(masks, dtype=np.uint64),
    ]
    pi, delta, fee, qty, data = [a.ctypes.data for a in arrays]
    stats = np.zeros(3, dtype=np.int64)
    errors = []

    @Callback
    def capture(cost, k, index):
        try:
            update(cost, [list(cols[i][1]) for i in index[:k]])
        except BaseException as e:
            errors.append(e)

    lib = load_native()
    remain = deadline - perf_counter()
    if remain <= 0:
        raise TimeoutError
    status = lib.cover(
        n,
        min(n, x.max_vehicles),
        x.vehicle_capacity,
        target,
        pi,
        delta,
        fee,
        len(prices.fees),
        qty,
        data,
        len(cols),
        remain,
        capture,
        stats.ctypes.data,
    )
    if errors:
        raise errors[0]
    if status < 0:
        raise ArithmeticError("Invalid integer search state")
    nodes, stored, bound = stats.tolist()
    return dict(complete=bool(status), nodes=nodes, memo=stored, bound=bound if status else None)


def refine(oracle, routes, k, seed, steps, deadline, update):
    """Purely primal. Initial and resulting paths carry no dual information."""
    n = oracle.n
    if (
        not 1 <= len(routes) <= k
        or any(not r for r in routes)
        or sorted(i for r in routes for i in r) != list(range(1, n + 1))
    ):
        raise ValueError("Invalid initial partition")
    data = np.array([i for r in routes for i in (*r, 0)], dtype=np.int32)
    errors = []

    @Callback
    def capture(cost, length, pointer):
        try:
            result = []
            r = []
            for j in pointer[:length]:
                if j:
                    r.append(j)
                else:
                    result.append(r)
                    r = []
            update(cost, result)
        except BaseException as e:
            errors.append(e)

    done = oracle.native.improve(
        n,
        min(n, k),
        oracle.data.ctypes.data,
        data.ctypes.data,
        len(data),
        seed,
        steps,
        max(0, deadline - perf_counter()),
        capture,
    )
    if errors:
        raise errors[0]
    if done < 0:
        raise RuntimeError("Native refinement failed")
    return done
