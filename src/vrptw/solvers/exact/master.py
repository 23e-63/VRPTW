"""Sparse LP price proposals and restricted primal solutions. No numerical proof is used."""

from __future__ import annotations

import math
from collections import defaultdict
from itertools import combinations
from time import perf_counter

import highspy as hs  # type: ignore[import-untyped]
import numpy as np

from vrptw.core.schema import Instance

from .oracle import D, PathCost, Prices, Triple


def optimizer(seed: int) -> hs.Highs:
    lp = hs.Highs()
    for key, value in (
        ("output_flag", False),
        ("threads", 1),
        ("parallel", "off"),
        ("random_seed", seed),
        ("presolve", "off"),
    ):
        if lp.setOptionValue(key, value) != hs.HighsStatus.kOk:
            raise RuntimeError(f"HiGHS option {key}")
    return lp


def mask_of(route) -> int:
    return sum(1 << (i - 1) for i in route)


def as_cover(x: Instance, paths: list[PathCost]):
    """Reject fractional/partial proposals, without using any solver's feasibility flag."""
    if not 1 <= len(paths) <= x.max_vehicles:
        return None
    if sorted(i for _, r in paths for i in r) != list(range(1, x.num_customers + 1)):
        return None
    return sum(c for c, _ in paths), [list(r) for _, r in paths]


def int_prices(raw, n, cuts) -> Prices:
    # Rounding is only a heuristic; the explicit integer pricing pass is mandatory.
    if len(raw) != n + 1 + len(cuts) or not all(math.isfinite(v) for v in raw):
        raise ArithmeticError("Non-finite proposed dual prices")
    p = (math.floor(raw[0] * D), *(math.floor(v * D) - 1 for v in raw[1 : n + 1]))
    fees = tuple((*t, math.ceil(-v * D)) for t, v in zip(cuts, raw[n + 1 :], strict=True) if v < 0)
    prices = Prices(p, fees)
    prices.check(n)
    return prices


def violations(basis: list):
    """Separate the <=1 rank-one inequalities for triples on fractional support."""
    pairs: dict = defaultdict(float)
    triples: dict = defaultdict(float)
    adj: dict = defaultdict(set)
    for seq, v in basis:
        if not 1e-8 < v < 1 - 1e-8:
            continue
        nodes = sorted(seq)
        for i, j in combinations(nodes, 2):
            pairs[i, j] += v
            adj[i].add(j)
        for t in combinations(nodes, 3):
            triples[t] += v
    for i, js in adj.items():
        for j, k in combinations(sorted(js), 2):
            value = pairs[i, j] + pairs[i, k] + pairs[j, k] - 2 * triples[i, j, k]
            if value > 1.00001:
                yield value, (i, j, k)


class Master:
    def __init__(self, x: Instance, least: int, seed: int, feasible: bool):
        self.x = x
        self.seed = seed
        self.n = x.num_customers
        self.lp = optimizer(seed)
        self.lp.setOptionValue("solver", "simplex")
        self.lp.addRow(least, min(x.max_vehicles, self.n) if feasible else self.n, 0, [], [])
        self.lp.addRows(
            self.n, np.ones(self.n), np.ones(self.n), 0, np.zeros(self.n, np.int32), [], []
        )
        self.cuts: dict[Triple, int] = {}
        self.columns: list[PathCost] = []
        self.index: dict[int, int] = {}
        self.values: list[float] = []
        self.basis: list = []

    def add(self, routes: list[PathCost]):
        first = len(self.columns)
        updates = 0
        for c, r in routes:
            m = mask_of(r)
            if m in self.index:
                k = self.index[m]
                if self.columns[k][0] <= c:
                    continue
                self.columns[k] = c, r
                if k < first:
                    self.lp.changeColCost(k, c)
            else:
                self.index[m] = len(self.columns)
                self.columns.append((c, r))
            updates += 1
        new = self.columns[first:]
        if new:
            ptr = []
            idx: list[int] = []
            for _, r in new:
                ptr.append(len(idx))
                idx.extend((0, *r))
                if self.cuts:
                    idx.extend(
                        row
                        for (a, b, c), row in self.cuts.items()
                        if (a in r) + (b in r) + (c in r) >= 2
                    )
            k = len(new)
            self.lp.addCols(
                k,
                [c for c, _ in new],
                np.zeros(k),
                np.full(k, hs.kHighsInf),
                len(idx),
                ptr,
                idx,
                np.ones(len(idx)),
            )
        return updates

    def proposal(self, deadline: float):
        left = deadline - perf_counter()
        if left <= 0:
            raise TimeoutError
        self.lp.setOptionValue("time_limit", self.lp.getRunTime() + left)
        self.lp.run()
        if perf_counter() >= deadline or self.lp.getModelStatus() == hs.HighsModelStatus.kTimeLimit:
            raise TimeoutError
        if self.lp.getModelStatus() != hs.HighsModelStatus.kOptimal:
            # Restricted LP infeasibility has no implication for the original problem.
            return None
        solution = self.lp.getSolution()
        p = int_prices(solution.row_dual, self.n, self.cuts)
        self.values = solution.col_value
        self.basis = [
            (r, v) for (_, r), v in zip(self.columns, self.values, strict=True) if v > 1e-8
        ]
        chosen = [col for col, v in zip(self.columns, self.values, strict=True) if v > 0.5]
        return p, as_cover(self.x, chosen)

    def separate(self, cap: int):
        ncuts = min(cap - len(self.cuts), 10)
        added = 0
        uses = [0] * (self.n + 1)
        for _, tri in sorted(violations(self.basis), reverse=True):
            if added >= ncuts:
                break
            if tri in self.cuts or max(uses[i] for i in tri) >= 2:
                continue
            key = mask_of(tri)
            indices = [v for m, v in self.index.items() if (m & key).bit_count() >= 2]
            self.cuts[tri] = self.n + 1 + len(self.cuts)
            self.lp.addRow(-hs.kHighsInf, 1, len(indices), indices, np.ones(len(indices)))
            for j in tri:
                uses[j] += 1
            added += 1
        return added


def restricted_incumbent(
    x: Instance,
    columns: list[PathCost],
    deadline: float,
    seed: int,
    initial: list[list[int]] | None = None,
):
    """Use a small integer master ONLY to get a feasible upper bound."""
    if perf_counter() >= deadline or not columns:
        return None
    ip = optimizer(seed)
    ip.setOptionValue("mip_rel_gap", 0.0)
    ip.setOptionValue("mip_abs_gap", 0.0)
    ip.setOptionValue("mip_heuristic_effort", 0.2)
    n = x.num_customers
    ip.addRow(0, x.max_vehicles, 0, [], [])
    ip.addRows(n, np.ones(n), np.ones(n), 0, np.zeros(n, np.int32), [], [])
    indices: list[int] = []
    ptr = []
    for _, r in columns:
        ptr.append(len(indices))
        indices.extend((0, *r))
    size = len(columns)
    ip.addCols(
        size,
        [c for c, _ in columns],
        np.zeros(size),
        np.ones(size),
        len(indices),
        ptr,
        indices,
        np.ones(len(indices)),
    )
    ids = np.arange(size, dtype=np.int32)
    ip.changeColsIntegrality(size, ids, np.ones(size, dtype=np.uint8))
    if initial:
        hint = {mask_of(r) for r in initial}
        use = [int(mask_of(r) in hint) for _, r in columns]
        if sum(use) == len(initial):
            ip.setSolution(size, ids, use)
    if perf_counter() >= deadline:
        return None
    ip.setOptionValue("time_limit", deadline - perf_counter())
    ip.run()
    s = ip.getSolution()
    if not s.value_valid:
        return None
    chosen = [col for col, v in zip(columns, s.col_value, strict=True) if v > 0.5]
    return as_cover(x, chosen)


def walk_prices(x, oracle, columns, least, seed, deadline):
    """Solve a price relaxation using repeatable walks, never routing customers this way.

    Master columns here count each visit, unlike in the elementary master.
    Every elementary route satisfies these pricing conditions.
    """
    from collections import Counter

    from .certificates import Certificate

    n = x.num_customers
    lp = optimizer(seed)
    lp.setOptionValue("solver", "simplex")
    lp.addRow(least, n, 0, [], [])
    lp.addRows(n, np.ones(n), np.ones(n), 0, np.zeros(n, np.int32), [], [])
    current = columns
    seen = {}
    while perf_counter() < deadline:
        before = lp.getNumCol()
        changes = 0
        for value, seq in current:
            key = tuple(sorted(seq))
            if key in seen:
                idx, c = seen[key]
                if value < c:
                    lp.changeColCost(idx, value)
                    seen[key] = idx, value
                    changes += 1
            else:
                # Fleet multiplier has coefficient one even if the walk has cycles.
                items = Counter((0, *key))
                idx = lp.getNumCol()
                lp.addCol(value, 0, hs.kHighsInf, len(items), list(items), list(items.values()))
                seen[key] = idx, value
        if before == lp.getNumCol() and not changes:
            return
        if perf_counter() >= deadline:
            return
        lp.setOptionValue("time_limit", lp.getRunTime() + deadline - perf_counter())
        lp.run()
        if lp.getModelStatus() != hs.HighsModelStatus.kOptimal:
            return
        p = int_prices(lp.getSolution().row_dual, n, ())
        ans = oracle.search(p, deadline, relaxed_walks=True)
        yield Certificate.make(x, p, ans.corrections)
        current = ans.routes
        if not current:
            return
