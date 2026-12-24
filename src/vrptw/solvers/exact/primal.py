"""Cheap primal proposals, independent of the arc verification and data construction."""

from __future__ import annotations

import random
from time import perf_counter

from vrptw.core.schema import Instance

from .oracle import PathCost


def seed_columns(x: Instance, seed: int, deadline: float, update) -> list[PathCost]:
    """Regret insertions. Record a complete incumbent as soon as one is available."""
    d = x.distance_matrix_int
    req = [(c.ready_time_int, c.due_date_int, c.service_time_int, c.demand) for c in x.nodes]
    a0, horizon = req[0][:2]
    cap = x.vehicle_capacity
    k = x.max_vehicles
    n = x.num_customers
    ids = list(range(1, n + 1))

    def cost(route):
        node = load = total = 0
        out = a0
        for j in route:
            a, b, s, q = req[j]
            load += q
            begin = max(out + d[node][j], a)
            if begin > b or load > cap:
                return None
            out = begin + s
            total += d[node][j]
            node = j
        return total + d[node][0] if out + d[node][0] <= horizon else None

    cols: list[PathCost] = []
    singleton = {}
    for i in ids:
        c = cost((i,))
        if c is not None:
            singleton[i] = c
            cols.append((c, (i,)))
    if len(singleton) != n:
        return cols
    if k >= n:
        update(sum(singleton.values()), [[i] for i in ids])
    if n <= 10 and k >= n:
        return cols

    rng = random.Random(seed)
    for rep in range(9):
        remain = set(ids)
        routes: list[PathCost] = []
        # Cache the best insertion into each existing route, invalidate only the changed row.
        choices: dict[int, dict[int, tuple[int, tuple[int, ...]]]] = {i: {} for i in ids}
        while remain and perf_counter() < deadline:
            selected = None
            for j in sorted(remain):
                cand = [(dc, u, r) for u, (dc, r) in choices[j].items()]
                if len(routes) < k:
                    cand.append((singleton[j], len(routes), (j,)))
                if not cand:
                    break
                cand.sort()
                dc, u, r = cand[0]
                regret = cand[1][0] - dc if len(cand) > 1 else singleton[j] + 40
                weight = rng.randrange(25) if rep >= 3 else 0
                rank = (regret + weight, -req[j][1], singleton[j], -j)
                if rep == 1:
                    rank = (singleton[j] - dc + weight, -req[j][1], singleton[j], -j)
                if rep == 2:
                    rank = (-req[j][1], regret, singleton[j], -j)
                if selected is None or rank > selected[0]:
                    selected = (rank, j, u, r)
            else:
                if selected is None:
                    raise RuntimeError("Empty regret step")
                _, j, index, path = selected
                value = cost(path)
                if value is None:
                    raise ArithmeticError("Stale insertion")
                if index == len(routes):
                    routes.append((value, path))
                else:
                    routes[index] = (value, path)
                remain.remove(j)
                cols.append((value, path))
                for node in remain:
                    choices[node].pop(index, None)
                    best = None
                    for h in range(len(path) + 1):
                        trial = path[:h] + (node,) + path[h:]
                        price = cost(trial)
                        if price is not None and (best is None or price < best[0]):
                            best = price, trial
                    if best:
                        choices[node][index] = (best[0] - value, best[1])
                continue
            break
        if not remain:
            update(sum(v for v, _ in routes), [list(r) for _, r in routes])
        if perf_counter() >= deadline or n <= 25 and rep >= 2:
            break
    return cols
