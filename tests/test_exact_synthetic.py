"""Fixed-seed differential checks, no registered instances or shared prices."""

import math
import random
from collections import Counter
from dataclasses import replace
from functools import lru_cache
from itertools import combinations
from time import perf_counter

from vrptw.core.distance import compute_distance_matrix_int
from vrptw.core.route_audit import audit_routes
from vrptw.core.schema import Customer, Instance, QuantizationSpec
from vrptw.solvers.exact.certificates import compressed, replay_certificate
from vrptw.solvers.exact.integer_routes import IntegerRouteSolver
from vrptw.solvers.exact.oracle import D, Oracle, Prices


def graph(points, k, q, H, s):
    ns = tuple(Customer(j, j, *xy, int(j > 0), 0, H, s if j else 0) for j, xy in enumerate(points))
    spec = QuantizationSpec()
    return Instance("review", len(ns) - 1, k, q, spec, ns, compute_distance_matrix_int(ns, spec))


def exact(x):
    n = x.num_customers
    by = [[] for i in range(n)]

    def step(m, i, t, q, d):
        for j, c in enumerate(x.nodes[1:], 1):
            b = 1 << (j - 1)
            if (m & b) or q + c.demand > x.vehicle_capacity:
                continue
            t1 = max(t + x.distance_matrix_int[i][j], c.ready_time_int)
            if t1 > c.due_date_int or t1 + c.service_time_int > x.depot.due_date_int:
                continue
            v = d + x.distance_matrix_int[i][j]
            if t1 + c.service_time_int + x.distance_matrix_int[j][0] <= x.depot.due_date_int:
                by[((m | b) & -(m | b)).bit_length() - 1].append(
                    (m | b, v + x.distance_matrix_int[j][0])
                )
            step(m | b, j, t1 + c.service_time_int, q + c.demand, v)

    step(0, 0, x.depot.ready_time_int, 0, 0)

    @lru_cache(None)
    def dp(m, k):
        if not m:
            return 0
        if not k:
            return math.inf
        return min(
            (c + dp(m ^ b, k - 1) for b, c in by[(m & -m).bit_length() - 1] if b & m == b),
            default=math.inf,
        )

    return dp((1 << n) - 1, x.max_vehicles)


def test_primal_and_proof_against_620_independent_partitions():
    A = IntegerRouteSolver()
    A.prepare(None)
    rng = random.Random(981012)
    counters = Counter()
    for it in range(620):
        n = rng.randrange(1, 9) if it < 300 else rng.randrange(11, 16)
        s = rng.choice([0, 1, 3])
        H = rng.randint(20, 72)
        q = rng.randint(5, 9)
        k = rng.randint(2, n + 2)
        g = graph([(rng.randint(0, 9), rng.randint(0, 9)) for i in range(n + 1)], k, q, H, s)
        ns = [replace(g.nodes[0], ready_time_int=rng.randrange(0, 4))]
        for c in g.nodes[1:]:
            a = rng.randrange(14)
            ns.append(
                replace(
                    c,
                    demand=rng.randint(2, 5),
                    ready_time_int=a,
                    due_date_int=a + rng.randint(8, H),
                    service_time_int=rng.randint(0, 3) if it % 2 else s,
                )
            )
        g = replace(g, nodes=tuple(ns))
        if it % 3 == 0:
            g = replace(
                g,
                distance_matrix_int=tuple(
                    tuple(0 if i == j else rng.randrange(0, 12) for j in range(n + 1))
                    for i in range(n + 1)
                ),
            )
        opt = exact(g)
        res = A.solve(g, 4.0, 42, {"long_horizon": 0 if it % 2 == 0 else 4096})
        counters[(res.status, n >= 11)] += 1
        if res.status == "OPTIMAL":
            assert res.objective_int == res.best_bound_int == opt, (it, res, opt)
        if res.status == "INFEASIBLE":
            assert opt == math.inf, (it, res, opt)
        if res.objective_int is not None:
            assert res.objective_int >= opt
            if it % 3:
                audit_routes(g, res.routes, res.objective_int)
        if res.best_bound_int is not None:
            assert res.best_bound_int <= opt
            replay_certificate(
                g, res.metadata["proof_data"], res.best_bound_int, perf_counter() + 1
            )
    assert sum(v for (status, _), v in counters.items() if status == "OPTIMAL") == 418
    assert sum(v for (status, _), v in counters.items() if status == "INFEASIBLE") == 202


def test_relaxed_and_compact_against_1200_reference_recursions():
    rng = random.Random(7410041)
    nr = rc = rw = rw2 = rm = ws = 0

    def trial(itr):
        nonlocal nr, rc, rw, rw2, rm, ws
        n = rng.randint(3, 8)
        H = rng.randrange(9, 40)
        z = rng.randrange(10) == 0
        Q = rng.randrange(4, 13)
        a0 = rng.randrange(3)
        ns = [Customer(0, 0, 0, 0, 0, a0, H, 0)]
        for i in range(1, n + 1):
            a = rng.randrange(H // 2)
            ns.append(
                Customer(i, i, 0, 0, rng.randint(1, 4), a, a + rng.randint(2, H), rng.randint(1, 4))
            )
        d = tuple(
            tuple(0 if z or i == j else rng.randint(0, 8) for j in range(n + 1))
            for i in range(n + 1)
        )
        x = Instance("s", n, n, Q, QuantizationSpec(), tuple(ns), d)
        oracle = Oracle(x)
        pm = 10**11 if itr % 11 == 0 else 18 * D
        p = Prices(tuple(rng.randint(-pm // 3, pm) for i in range(n + 1)))

        @lru_cache(None)
        def f(h, i, t):
            best = d[i][0] * D if t + d[i][0] <= H else math.inf
            for j in range(1, n + 1):
                if j == i or j == h or ns[i].demand + ns[j].demand > Q:
                    continue
                a = max(t + d[i][j], ns[j].ready_time_int)
                if a > ns[j].due_date_int or a + ns[j].service_time_int > H:
                    continue
                best = min(best, d[i][j] * D - p.p[j] + f(i, j, a + ns[j].service_time_int))
            return best

        best = [0] * n
        for i in range(1, n + 1):
            a = max(a0 + d[0][i], ns[i].ready_time_int)
            if a > ns[i].due_date_int or a + ns[i].service_time_int > H or ns[i].demand > Q:
                continue
            best[i - 1] = min(
                0, D * d[0][i] - p.p[0] - p.p[i] + f(0, i, a + ns[i].service_time_int)
            )
        w = oracle.search(p, perf_counter() + 2, relaxed_walks=True)
        assert w.complete and tuple(best) == w.corrections, (itr, w, best)
        assert len(w.routes) == sum(v < 0 for v in best)
        for c, r in w.routes:
            assert c == sum(d[i][j] for i, j in zip((0, *r), (*r, 0), strict=True))
            assert p.reduced(c, r) == best[r[0] - 1]
            cur = a0
            h = i = 0
            for j in r:
                assert j != h and j != i
                assert ns[i].demand + ns[j].demand <= Q
                start = max(cur + d[i][j], ns[j].ready_time_int)
                assert start <= ns[j].due_date_int
                cur = start + ns[j].service_time_int
                h, i = i, j
            assert cur + d[i][0] <= H
            rw += 1
            rw2 += len(set(r)) < len(r)
        approx = oracle.search(p, perf_counter() + 1, per_first=1)
        assert all(u <= v for u, v in zip(w.corrections, approx.corrections, strict=True))
        fees = tuple(
            (*c, rng.randint(0, pm))
            for c in combinations(range(1, n + 1), 3)
            if rng.random() < 0.25
        )
        p2 = Prices(p.p, fees)
        limits = tuple(rng.randint(-pm, 2 * pm) for i in range(1, n + 1))
        full = oracle.search(p2, perf_counter() + 1, limits=limits)
        reduced = oracle.search(p2, perf_counter() + 1, limits=limits, compact=True)
        assert full.complete and reduced.complete
        rawset = set(full.routes)
        assert all(r in rawset for r in reduced.routes)

        def norm(r):
            return {mask: c for mask, (c, seq) in compressed(r).items()}

        assert norm(full.routes) == norm(reduced.routes)
        assert len(reduced.routes) == len(norm(full.routes))
        rows = sum(len(r) + 2 for c, r in reduced.routes)
        if rows:
            cap = oracle.search(p2, perf_counter() + 1, limits=limits, compact=True, words=rows)
            assert cap.complete and cap.routes == reduced.routes
            incomplete = oracle.search(
                p2, perf_counter() + 1, limits=limits, compact=True, words=rows - 1
            )
            assert not incomplete.complete and not incomplete.routes
            ws += 1
        nr += len(full.routes)
        rc += len(reduced.routes)
        rm += 1

    for itr in range(1200):
        trial(itr)
    assert (rm, rw, rw2, nr, rc, ws) == (1200, 5163, 1385, 30719, 17166, 1165)
