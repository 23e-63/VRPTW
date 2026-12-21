"""Cross-check the entire priced universe independently of the proposed DP rules."""

import itertools
import random
from time import perf_counter

import pytest

from vrptw.core.distance import compute_distance_matrix_int
from vrptw.core.schema import Customer, Instance, QuantizationSpec
from vrptw.solvers.exact.oracle import D, Oracle, Prices


def fixture(rng: random.Random, n: int, *, zero=False) -> Instance:
    customers = [Customer(0, 0, 0, 0, 0, 0, 51, 0)]
    for j in range(1, n + 1):
        x, y = rng.randint(-6, 6), rng.randint(-6, 6)
        if zero and j <= 2:
            x = y = 0
        a = rng.randint(0, 26) if not zero else 0
        customers.append(
            Customer(
                j,
                j,
                x,
                y,
                rng.randint(1, 6),
                a,
                a + rng.randint(8, 35),
                0 if zero else rng.randint(1, 6),
            )
        )
    nodes = tuple(customers)
    spec = QuantizationSpec()
    return Instance(
        "unit",
        n,
        rng.randint(1, 4),
        rng.randint(8, 20),
        spec,
        nodes,
        compute_distance_matrix_int(nodes, spec),
    )


def brute_routes(x):
    for k in range(1, x.num_customers + 1):
        for r in itertools.permutations(range(1, x.num_customers + 1), k):
            t = x.depot.ready_time_int
            dist = prev = q = 0
            for i in (*r, 0):
                c = x.nodes[i]
                q += c.demand
                dist += x.distance_matrix_int[prev][i]
                t = max(t + x.distance_matrix_int[prev][i], c.ready_time_int)
                if t > c.due_date_int or q > x.vehicle_capacity:
                    break
                t += c.service_time_int
                prev = i
            else:
                yield dist, r


@pytest.mark.parametrize("zero", [False, True])
def test_per_first_oracle_and_incomplete_bounds(zero):
    rng = random.Random(47539)
    for n in (3, 4, 5, 6, 7, 7):
        x = fixture(rng, n, zero=zero)
        routes = list(brute_routes(x))
        oracle = Oracle(x)
        fees = tuple(
            (*t, rng.randint(0, 10 * D))
            for t in itertools.combinations(range(1, n + 1), 3)
            if rng.random() < 0.4
        )
        p = Prices(tuple(rng.randint(-4 * D, 15 * D) for _ in range(n + 1)), fees)
        opt = [
            min([0] + [p.reduced(c, r) for c, r in routes if r[0] == i]) for i in range(1, n + 1)
        ]
        end = perf_counter() + 5
        resp = oracle.search(p, end)
        assert resp.complete
        assert resp.corrections == tuple(opt)
        assert sorted((r[0], p.reduced(c, r)) for c, r in resp.routes) == [
            (i, k) for i, k in enumerate(opt, 1) if k < 0
        ]
        thresholds = tuple(i + rng.randrange(9 * D) for i in opt)
        counted = oracle.search(p, end, limits=thresholds)
        assert counted.complete
        assert sorted(counted.routes) == sorted(
            (c, r) for c, r in routes if p.reduced(c, r) <= thresholds[r[0] - 1]
        )
        partial = oracle.search(p, end, per_first=1)
        assert all(a <= b for a, b in zip(partial.corrections, opt, strict=True))
        assert not oracle.search(p, end, limits=(100 * D,) * n, words=1).complete
        with pytest.raises(TimeoutError):
            oracle.search(p, 0)


def test_rounded_nonmetric_no_shortcut():
    nodes = tuple(Customer(i, i, i, i, int(i > 0), 0, 4, 0) for i in range(3))
    s = QuantizationSpec()
    d = compute_distance_matrix_int(nodes, s)
    assert d[0][1] + d[1][2] < d[0][2]
    x = Instance("nonmetric", 2, 2, 2, s, nodes, d)
    t = perf_counter() + 3
    result = Oracle(x).search(Prices((0, 0, 0)), t, limits=(10 * D,) * 2)
    assert result.complete and sorted(result.routes) == sorted(brute_routes(x))
    # If only the direct return is too late a feasible extension may still exist.
    from dataclasses import replace

    nodes = (replace(nodes[0], due_date_int=5), *nodes[1:])
    x = replace(x, nodes=nodes)
    result = Oracle(x).search(Prices((0, 0, 0)), t, limits=(10 * D,) * 2)
    assert result.complete and (5, (2, 1)) in result.routes
    assert (6, (2,)) not in result.routes


def test_integer_covers_against_all_partitions_and_cost_cutoffs():
    from functools import lru_cache

    from vrptw.solvers.exact.certificates import Certificate, compressed, fleet
    from vrptw.solvers.exact.oracle import cover_search

    rng = random.Random(8572)
    count = 0
    for sample in range(55):
        n = 3 + sample % 5
        x = fixture(rng, n, zero=sample % 3 == 0)
        if fleet(x)[0] > fleet(x)[1]:
            continue
        all_cols = compressed(list(brute_routes(x)))

        @lru_cache(None)
        def optimum(mask, k, pool=all_cols):
            if not mask:
                return 0
            return min(
                (
                    c + optimum(mask ^ m, k - 1)
                    for m, (c, _) in pool.items()
                    if k and (mask & m) == m and (m & -mask & mask)
                ),
                default=10**6,
            )

        z = optimum((1 << n) - 1, x.max_vehicles)
        fees = tuple(
            (*t, rng.randint(0, 8 * D)) for t in itertools.combinations(range(1, n + 1), 3)
        )
        p = Prices(tuple(rng.randint(-8 * D, 12 * D) for _ in range(n + 1)), fees)
        end = perf_counter() + 5
        ora = Oracle(x)
        # Exercise both full pricing and intentionally relaxed corrections.
        answer = ora.search(p, end, per_first=1 if sample % 2 == 0 else 0)
        cert = Certificate.make(x, p, answer.corrections)
        assert cert.lower <= z
        for target in [z - 1, z, z + 3] if z < 10**6 else [100]:
            if target < cert.lower:
                continue
            active = ora.search(p, end, limits=cert.limits(target))
            assert active.complete
            incumbents = []
            result = cover_search(
                x,
                p,
                cert.corrections,
                compressed(active.routes),
                target,
                end,
                lambda val, r, trail=incumbents: trail.append((val, r)),
            )
            assert result["complete"]
            assert result["bound"] == min(target + 1, z)
            assert bool(incumbents) == (z <= target)
            if incumbents:
                from vrptw.core.route_audit import audit_routes

                assert incumbents[-1][0] == z
                for c, r in incumbents:
                    audit_routes(x, r, c)
            count += 1
    assert count >= 50


def test_three_member_fee_once_and_critical_equality():
    # All three members on one route trigger only one penalty. A prefix serving
    # only customer 2 must not dominate a prefix visiting customer 1 then 2.
    s = QuantizationSpec()
    nodes = (
        Customer(0, 0, 0, 0, 0, 0, 40, 0),
        Customer(1, 1, 1, 0, 1, 1, 1, 10),
        Customer(2, 2, 2, 0, 1, 12, 12, 10),
        Customer(3, 3, 3, 0, 1, 23, 23, 10),
    )
    x = Instance("tie", 3, 1, 3, s, nodes, compute_distance_matrix_int(nodes, s))
    p = Prices((0, 0, 0, 0), ((1, 2, 3, 8),))
    response = Oracle(x).search(p, perf_counter() + 2, limits=(6 * D + 8,) * 3)
    assert (6, (1, 2, 3)) in response.routes
    assert p.reduced(6, (1, 2, 3)) == 6 * D + 8
    from vrptw.solvers.registry import get_solver

    assert get_solver("exact_dp").solve(x, 5, 1, {}).objective_int == 6


def test_replay_catches_false_claims_and_time_limits():
    from dataclasses import asdict

    from vrptw.core.route_audit import audit_run
    from vrptw.solvers.exact.certificates import replay_certificate
    from vrptw.solvers.registry import get_solver

    x = fixture(random.Random(234), 4)
    from dataclasses import replace

    x = replace(x, max_vehicles=4)
    alg = get_solver("exact_dp")
    result = alg.solve(x, 5, 42, {})
    assert result.status == "OPTIMAL"
    audit_run(x, asdict(result))
    payload = result.metadata["proof_data"]
    assert replay_certificate(x, payload, result.objective_int)["kind"] in ("partition", "priced")
    with pytest.raises(ArithmeticError):
        replay_certificate(x, dict(payload, base=0), result.objective_int)
    with pytest.raises(ArithmeticError, match="better solution"):
        replay_certificate(x, payload, result.objective_int + 1)
    stopped = alg.solve(x, 5, 42, {"enumeration_words": 1})
    audit_run(x, asdict(stopped))
    assert stopped.status == "FEASIBLE" and stopped.stop_reason == "RESOURCE_LIMIT"
    assert stopped.best_bound_int <= result.objective_int <= stopped.objective_int
    with pytest.raises(ValueError):
        alg.solve(x, 5, 42, {"relative_gap_limit": 0.05})
    with pytest.raises(ValueError):
        Oracle(x).search(Prices((0,) * (x.scale + 1), ((1, 1, 2, 4),)), perf_counter() + 1)


def test_full_window_permutations_collapsed_and_proof_replayed():
    from vrptw.solvers.exact.certificates import replay_certificate
    from vrptw.solvers.registry import get_solver

    nodes = tuple(Customer(i, i, i, 0, int(i > 0), 0, 230, 10 if i else 0) for i in range(11))
    spec = QuantizationSpec()
    x = Instance("line", 10, 25, 100, spec, nodes, compute_distance_matrix_int(nodes, spec))
    solver = get_solver("exact_dp")
    solver.prepare(x)
    result = solver.solve(x, 30, 42, {})
    assert result.status == "OPTIMAL" and result.objective_int == result.best_bound_int == 20
    assert result.metadata["stages"][0]["columns"] <= 1023
    replay_certificate(x, result.metadata["proof_data"], 20)
    short = Oracle(x).search(
        Prices((0,) * 11), perf_counter() + 5, limits=(1000 * D,) * 10, compact=True, words=20
    )
    assert not short.complete and not short.routes


def test_relaxation_walk_counts_and_refinement():
    from vrptw.core.route_audit import audit_routes
    from vrptw.solvers.exact.certificates import compressed
    from vrptw.solvers.exact.oracle import refine

    for n in (4, 5, 6, 7):
        rng = random.Random(86 + n)
        x = fixture(rng, n)
        end = perf_counter() + 5
        o = Oracle(x)
        p = Prices((0, *(rng.randint(3 * D, 30 * D) for _ in range(n))))
        walks = o.search(p, end, relaxed_walks=True)
        exact = o.search(p, end)
        assert all(lo <= hi for lo, hi in zip(walks.corrections, exact.corrections, strict=True))
        for c, r in walks.routes:
            assert p.reduced(c, r) == walks.corrections[r[0] - 1]
        lim = (300 * D,) * n
        compact = o.search(p, end, limits=lim, compact=True)

        def costs(rows):
            return {k: v for k, (v, _) in compressed(rows).items()}

        assert costs(compact.routes) == costs(list(brute_routes(x)))
    nodes = tuple(Customer(i, i, i, 0, int(i > 0), 0, 80, 5 if i else 0) for i in range(10))
    spec = QuantizationSpec()
    x = Instance("refine", 9, 9, 4, spec, nodes, compute_distance_matrix_int(nodes, spec))
    solutions = []
    refine(
        Oracle(x),
        [[i] for i in range(1, 10)],
        9,
        55,
        40,
        perf_counter() + 3,
        lambda c, r: solutions.append((c, r)),
    )
    assert solutions and solutions[-1][0] < 90
    for c, r in solutions:
        audit_routes(x, r, c)
