"""Replayable integer lower bounds independent of the floating-point optimizer."""

from __future__ import annotations

import math
from dataclasses import dataclass
from time import perf_counter

from vrptw.core.schema import Instance

from .oracle import D, Oracle, PathCost, Prices, cover_search


def fleet(x: Instance) -> tuple[int, int]:
    q = sum(c.demand for c in x.nodes)
    return (q + x.vehicle_capacity - 1) // x.vehicle_capacity, min(x.max_vehicles, x.num_customers)


def compressed(routes: list[PathCost], deadline: float = math.inf) -> dict[int, PathCost]:
    pool: dict[int, PathCost] = {}
    for k, item in enumerate(routes):
        if k % 2048 == 0 and perf_counter() >= deadline:
            raise TimeoutError
        mask = sum(1 << (j - 1) for j in item[1])
        if mask not in pool or item < pool[mask]:
            pool[mask] = item
    return pool


@dataclass(frozen=True)
class Certificate:
    prices: Prices
    corrections: tuple[int, ...]
    base: int

    @classmethod
    def make(cls, x: Instance, p: Prices, delta: tuple[int, ...]):
        n = x.num_customers
        p.check(n)
        if len(delta) != n or any(type(v) is not int or not -(10**15) <= v <= 0 for v in delta):
            raise ValueError("First-customer penalty range")
        least, most = fleet(x)
        return cls(p, delta, p.base(least, most, delta))

    @property
    def lower(self):
        return -(-self.base // D)

    def limits(self, target):
        # A simple n<=100 route has |g| < 1.3e14 under the checked price,
        # arc and cut ranges. Clamp a loose relaxation at a safely larger value.
        return tuple(
            max(-(10**15), min(10**15, target * D - self.base + v)) for v in self.corrections
        )


def departure_bound(x: Instance):
    """Minimum arc out of each customer plus at least ceil(total demand/Q) depot arcs."""
    d = x.distance_matrix_int
    n = x.num_customers
    out = tuple(D * min(c for j, c in enumerate(row) if i != j) for i, row in enumerate(d))
    return Certificate.make(x, Prices(out), (0,) * n)


def replay_certificate(x: Instance, payload: dict, lower: int, deadline: float = math.inf):
    """Refute a better solution by a fresh search, without LP, MIP or the claimed routes.

    A complete enumeration at L-1 both checks every delta and excludes every
    improving cover. With L at the dual bound only reduced-cost negativity
    needs to be checked. The native integer kernels are reused, so this is an
    audit of a reproducible derivation, not a second algorithm.
    """
    if type(lower) is not int or not 0 <= lower <= 500_000_000:
        raise ValueError("Invalid lower bound")
    p = Prices(tuple(payload["prices"]["p"]), tuple(map(tuple, payload["prices"]["fees"])))
    cert = Certificate.make(x, p, tuple(payload["corrections"]))
    if payload["base"] != cert.base:
        raise ArithmeticError("Incorrect dual objective")
    oracle = Oracle(x)
    target = lower - 1
    # First reject *any* negative adjusted route, before merging permutations.
    bounds = tuple(d - 1 for d in cert.corrections)
    check = oracle.search(p, deadline, limits=bounds, words=1)
    if not check.complete:
        if perf_counter() >= deadline:
            raise TimeoutError
        raise ArithmeticError("Invalid first-customer lower bound")
    if cert.lower >= lower:
        return dict(kind="priced", expanded=check.expanded, columns=0, nodes=0)
    result = oracle.search(p, deadline, limits=cert.limits(target), words=16_000_000, compact=True)
    if not result.complete:
        raise RuntimeError("Incomplete certificate replay")
    pool = compressed(result.routes, deadline)

    def reject(cost, routes):
        raise ArithmeticError(f"Found a better solution of cost {cost}: {routes}")

    stats = cover_search(x, p, cert.corrections, pool, target, deadline, reject)
    if not stats["complete"] or stats["bound"] != lower:
        raise RuntimeError("Incomplete threshold certificate")
    return dict(kind="partition", expanded=result.expanded, columns=len(pool), nodes=stats["nodes"])
