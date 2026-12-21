"""Independent checks for the offline reverse-time certificate examiner."""

from itertools import permutations
from pathlib import Path
from random import Random

import pytest

from vrptw.analysis.reverse_proof import (
    UNIT,
    Map,
    primal,
    read_map,
    reject_better,
    reverse_columns,
    verify_bound,
)


def test_reverse_xml_requires_vehicle_profile_and_fields():
    raw = Path("data/xml/standard/n100/R101_100.xml").read_bytes()
    assert read_map(raw, "R101", 100).capacity == 200
    with pytest.raises(ValueError, match="Missing vehicle profile"):
        read_map(raw.replace(b"vehicle_profile", b"missing_profile"), "R101", 100)
    with pytest.raises(ValueError, match="Missing XML field capacity"):
        read_map(raw.replace(b"capacity", b"empty_capacity"), "R101", 100)


def test_refuse_inflated_bound_and_wrong_primal():
    x = Map(1, 1, 7, [3], [[0]], [3], [3], [1], [1])
    empty = {"base": 0, "prices": {"p": [0, 0], "fees": []}, "corrections": [0]}
    assert verify_bound(x, empty, 6)["lower"] == 6
    with pytest.raises(ValueError, match="cover below"):
        verify_bound(x, empty, 7)
    bad = {"base": 7 * UNIT, "prices": {"p": [0, 7 * UNIT], "fees": []}, "corrections": [0]}
    with pytest.raises(ValueError, match="Negative"):
        verify_bound(x, bad, 7)
    assert primal(x, [[1]], 6) == 6
    with pytest.raises(ValueError, match="total cost"):
        primal(x, [[1]], 7)
    x.end = 6
    with pytest.raises(ValueError, match="Too late"):
        primal(x, [[1]], 6)


def test_reverse_pool_and_exact_cover_against_all_forward_orders():
    rng = Random(80493)
    counts = [0, 0]
    for iteration in range(48):
        n = 1 + iteration % 7
        # Positive service, symmetric travel. Rounding need not preserve the
        # triangle inequality, so permit nonmetric matrices and zero arcs.
        d = [[0] * n for _ in range(n)]
        for i in range(n):
            for j in range(i):
                d[i][j] = d[j][i] = rng.randrange(8)
        x = Map(
            7,
            rng.randint(1, n),
            32,
            [rng.randint(0, 9) for _ in range(n)],
            d,
            [rng.randrange(8) for _ in range(n)],
            [rng.randint(12, 30) for _ in range(n)],
            [rng.randint(1, 4) for _ in range(n)],
            [rng.randint(1, 4) for _ in range(n)],
        )
        # Min outgoing costs give nonnegative adjusted weights on every route.
        p = [
            min([x.home[i], *(v for j, v in enumerate(row) if i != j)]) * UNIT
            for i, row in enumerate(d)
        ]
        lam = rng.randint(-UNIT, min(x.home) * UNIT)
        fees = [(7 << i, rng.randint(0, 2 * UNIT)) for i in range(max(0, n - 2))]
        all_orders = {}
        for length in range(1, n + 1):
            for seq in permutations(range(n), length):
                if sum(x.quantity[i] for i in seq) > x.capacity:
                    continue
                when = distance = 0
                for j, i in enumerate(seq):
                    leg = x.home[i] if not j else d[seq[j - 1]][i]
                    distance += leg
                    when = max(x.a[i], when + leg)
                    if when > x.b[i]:
                        break
                    when += x.service[i]
                else:
                    if when + x.home[i] > x.end:
                        continue
                    value = distance + x.home[i]
                    key = sum(1 << i for i in seq)
                    fee = sum(f for mask, f in fees if (key & mask).bit_count() >= 2)
                    weight = value * UNIT - lam - sum(p[i] for i in seq) + fee
                    if key not in all_orders or value < all_orders[key][0]:
                        all_orders[key] = value, weight
        cutoff = rng.randrange(1, 30 * UNIT)
        limited, _ = reverse_columns(x, p, lam, fees, cutoff)
        assert limited == {m: v for m, v in all_orders.items() if v[1] <= cutoff}
        whole, _ = reverse_columns(x, p, lam, fees, 100 * UNIT)
        assert whole == all_orders
        # Subset DP indexed by selected clients and exact trip count.
        costs = {0: 0}
        target = rng.randrange(6, 52)
        feasible = False
        for _ in range(x.fleet):
            more = {}
            for before, total in costs.items():
                for mask, (cost, _) in all_orders.items():
                    if before & mask == 0:
                        both = before | mask
                        more[both] = min(more.get(both, 10**9), total + cost)
            costs = more
            feasible |= costs.get((1 << n) - 1, 10**9) <= target
        counts[int(feasible)] += 1
        if feasible:
            with pytest.raises(ValueError, match="cover below"):
                reject_better(x, whole, p, lam, fees, target)
        else:
            assert reject_better(x, whole, p, lam, fees, target) > 0
    assert min(counts) > 5
