"""Read-only check of existing R1G3 claims. No solver imports, pricing oracle or hints.

Read the original XML rather than the solver input matrix. Verify both primal
values in reverse time. To attack a stated lower bound, move all corrections
into the customer prices, scan routes backwards and look for a contradiction
using bitsets of compatible rows. Never seek, replace or upgrade a run result.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache
from math import isqrt
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

UNIT = 100_000
INF = 1 << 56


def need(ok, message):
    if not ok:
        raise ValueError(message)


@dataclass
class Map:
    # Customers are indexed from zero internally. The depot is stored separately.
    capacity: int
    fleet: int
    end: int
    home: list[int]
    drive: list[list[int]]
    a: list[int]
    b: list[int]
    service: list[int]
    quantity: list[int]


def read_map(raw: bytes, name: str, size: int) -> Map:
    def number(node: ET.Element, tag: str) -> int:
        text = node.findtext(tag)
        if text is None or not text.strip():
            raise ValueError(f"Missing XML field {tag}")
        return int(text)

    root = ET.fromstring(raw)
    need(root.findtext("info/name") == f"{name}_{size:03}", "Unexpected XML name")
    profile = root.find("fleet/vehicle_profile")
    if profile is None:
        raise ValueError("Missing vehicle profile")
    need(
        profile.findtext("departure_node") == profile.findtext("arrival_node") == "0", "Wrong depot"
    )
    points = root.findall("network/nodes/node")
    orders = root.findall("requests/request")
    need([int(p.attrib["id"]) for p in points] == list(range(size + 1)), "Node order")
    need([int(r.attrib["node"]) for r in orders] == list(range(1, size + 1)), "Request order")
    coords = [(number(p, "cx"), number(p, "cy")) for p in points]

    def arc(u, v):
        square = (u[0] - v[0]) ** 2 + (u[1] - v[1]) ** 2
        return (isqrt(4 * square) + 1) // 2

    def values(field: str) -> list[int]:
        return [number(r, field) for r in orders]

    x = Map(
        number(profile, "capacity"),
        int(profile.attrib["number"]),
        number(profile, "max_travel_time"),
        [arc(coords[0], v) for v in coords[1:]],
        [[arc(u, v) for v in coords[1:]] for u in coords[1:]],
        values("tw/start"),
        values("tw/end"),
        values("service_time"),
        values("quantity"),
    )
    need(
        1 <= size <= 100 and 0 < x.end <= 1000 and min(x.service) > 0 and min(x.quantity) > 0,
        "Outside the R1G3 domain",
    )
    return x


def primal(x: Map, paths, distance):
    if paths is None:
        need(distance is None, "Missing routes")
        return None
    n = len(x.a)
    need(0 < len(paths) <= x.fleet and all(paths), "Vehicle count")
    need(sorted(i for row in paths for i in row) == list(range(1, n + 1)), "Coverage")
    total = 0
    for row in paths:
        seq = [i - 1 for i in row]
        need(sum(x.quantity[i] for i in seq) <= x.capacity, "Overload")
        latest = x.end
        nxt = None
        for i in reversed(seq):
            leg = x.home[i] if nxt is None else x.drive[i][nxt]
            latest = min(x.b[i], latest - leg - x.service[i])
            need(latest >= x.a[i], "Too late to service")
            total += leg
            nxt = i
        need(x.home[seq[0]] <= latest, "Impossible departure")
        total += x.home[seq[0]]
    need(total == distance, "Incorrect total cost")
    return total


def prefix_costs(x: Map, prices: list[int]) -> np.ndarray:
    """C[t,i,j]: lower bound BEFORE visiting i by t, with j as the next stop.

    Consider preceding customer h!=i,j, or departure from the depot. Repeated
    visits and excess load can only relax the bound. All transitions reduce
    time by at least 1. Compute all exclusions by two inclusive array scans.
    """
    n = len(prices)
    p = np.asarray(prices, dtype=np.int64)
    need(n == len(x.a) and all(abs(v) <= 10**15 + 10**11 for v in prices), "Unsafe price")
    # int64 is ample even for 1000 steps of this relaxed recurrence. Every
    # legal simple route has at most 100 legs into customers.
    grid = np.empty((x.end + 1, n, n + 1), dtype=np.int64)
    d = np.asarray(x.drive, dtype=np.int64).T
    charge = d * UNIT - p
    transition = d + np.asarray(x.service)
    a, b, h = np.array(x.a), np.array(x.b), np.array(x.home)
    demands = np.asarray(x.quantity)
    ok = (demands[:, None] + demands <= x.capacity) & ~np.eye(n, dtype=bool)
    i, j = np.arange(n)[:, None], np.arange(n)[None, :]
    grid[0].fill(INF)
    for t in range(x.end + 1):
        prev = np.minimum(t - transition, b)
        candidates = np.where(
            ok & (prev >= a),
            grid[np.maximum(0, prev), j, i] + charge,
            INF,
        )
        current = grid[t]
        current[:] = np.where(h <= t, UNIT * h, INF)[:, None]
        forward = np.minimum.accumulate(candidates, axis=1)
        backward = np.minimum.accumulate(candidates[:, ::-1], axis=1)[:, ::-1]
        np.minimum(current[:, 1:], forward, out=current[:, 1:])
        np.minimum(current[:, : n - 1], backward[:, 1:], out=current[:, : n - 1])
    return grid


def indices(mask):
    while mask:
        v = mask & -mask
        yield v.bit_length() - 1
        mask -= v


def reverse_columns(x, p, fleet_price, fees, threshold):
    """Prove nonnegativity and retain the cheapest ordering of each eligible mask."""
    prefix = prefix_costs(x, p)
    n = len(p)
    triggers = [[(m ^ (1 << i), fee) for m, fee in fees if m & (1 << i)] for i in range(n)]
    pool = {}
    expanded = 0

    @lru_cache(maxsize=4096)
    def candidates(i, t):
        choices = []
        for h, d in enumerate(x.drive[i]):
            if h == i:
                continue
            start = min(x.b[h], t - d - x.service[h])
            if start < x.a[h]:
                continue
            price = UNIT * d - p[h]
            choices.append((price + int(prefix[start, h, i]), h, start, d, price))
        return sorted(choices)

    def extend(i, t, visited, available, cost, adjusted):
        nonlocal expanded
        expanded += 1
        if x.home[i] <= t:
            weight = adjusted + UNIT * x.home[i]
            need(weight >= 0, "Negative adjusted cost on a valid route")
            if weight <= threshold:
                suggestion = (cost + x.home[i], weight)
                if visited not in pool or suggestion < pool[visited]:
                    pool[visited] = suggestion
        for lb, h, start, d, price in candidates(i, t):
            if adjusted + lb > threshold:
                break
            if visited & (1 << h) or available < x.quantity[h]:
                continue
            fee = sum(f for mask, f in triggers[h] if (mask & visited).bit_count() == 1)
            if adjusted + lb + fee <= threshold:
                extend(
                    h,
                    start,
                    visited | (1 << h),
                    available - x.quantity[h],
                    cost + d,
                    adjusted + price + fee,
                )

    for i in range(n):
        t = min(x.b[i], x.end - x.home[i] - x.service[i])
        z = UNIT * x.home[i] - p[i] - fleet_price
        if t >= x.a[i] and x.quantity[i] <= x.capacity and z + int(prefix[t, i, n]) <= threshold:
            extend(i, t, 1 << i, x.capacity - x.quantity[i], x.home[i], z)
    candidates.cache_clear()
    return pool, expanded


def reject_better(x, columns, prices, fleet_price, fees, target):
    """Exact-cover contradiction check. The bit positions index whole routes."""
    rows = sorted((w, m, c) for m, (c, w) in columns.items())
    n = len(prices)
    weights = [w for w, _, _ in rows]
    size = len(weights)
    incidence = [bytearray((size + 7) // 8) for _ in range(n)]
    loads = []
    for k, (_, m, _) in enumerate(rows):
        quantity = 0
        for i in indices(m):
            incidence[i][k // 8] |= 1 << (k % 8)
            quantity += x.quantity[i]
        loads.append(quantity)
    through = [int.from_bytes(v, "little") for v in incidence]

    @lru_cache(maxsize=min(size, 320_000_000 // max(1, size)))
    def clashes(m):
        forbidden = 0
        for i in indices(m):
            forbidden |= through[i]
        return forbidden

    least_spent = {}
    states = 0

    def visit(unserved, eligible, k, qty, spent, total_price):
        nonlocal states
        states += 1
        need(unserved != 0 or spent > target, "Found a cover below the reported lower bound")
        if spent > target or qty > k * x.capacity or not eligible:
            return
        state = unserved, k
        if least_spent.get(state, target + 1) <= spent:
            return
        if len(least_spent) < 600_000:
            least_spent[state] = spent
        min_count = (qty + x.capacity - 1) // x.capacity
        max_count = min(k, unserved.bit_count())
        available = sum(f for m, f in fees if (m & unserved).bit_count() >= 2)
        # For every completion, sum(weights) <= remaining scaled cost minus
        # remaining prices minus the fleet term plus this maximal fee sum.
        slack = (
            (target - spent) * UNIT
            - total_price
            - min(min_count * fleet_price, max_count * fleet_price)
        )
        slack += available
        limit = bisect_right(weights, slack)
        possible = eligible & ((1 << limit) - 1)
        if not possible:
            return
        choices = possible
        width = choices.bit_count()
        for i in indices(unserved):
            options = possible & through[i]
            if not options:
                return
            count = options.bit_count()
            if count < width:
                choices, width = options, count
        for row in indices(choices):
            _, mask, cost = rows[row]
            visit(
                unserved ^ mask,
                eligible & ~clashes(mask),
                k - 1,
                qty - loads[row],
                spent + cost,
                total_price - sum(prices[i] for i in indices(mask)),
            )

    visit((1 << n) - 1, (1 << size) - 1, x.fleet, sum(x.quantity), 0, sum(prices))
    clashes.cache_clear()
    least_spent.clear()
    return states


def verify_bound(x: Map, certificate, lower: int):
    n = len(x.quantity)
    data = certificate["prices"]
    fleet_price, *suggestion = data["p"]
    corrections = certificate["corrections"]
    need(len(suggestion) == len(corrections) == n, "Missing price")
    need(all(type(v) is int and abs(v) <= 10**11 for v in data["p"]), "Bad price")
    need(all(type(v) is int and -(10**15) <= v <= 0 for v in corrections), "Bad correction")
    need(type(lower) is int and 0 <= lower <= 10**8, "Bad bound")
    prices = [v + delta for v, delta in zip(suggestion, corrections, strict=True)]
    fees = []
    for a, b, c, f in data["fees"]:
        need(1 <= a < b < c <= n and type(f) is int and 0 <= f <= 10**11, "Bad triple")
        fees.append(((1 << (a - 1)) | (1 << (b - 1)) | (1 << (c - 1)), f))
    least = (sum(x.quantity) + x.capacity - 1) // x.capacity
    most = min(n, x.fleet)
    need(least <= most, "Inconsistent fleet")
    base = (
        sum(prices) + min(k * fleet_price for k in range(least, most + 1)) - sum(f for _, f in fees)
    )
    need(base == certificate["base"], "Base mismatch")
    threshold = UNIT * (lower - 1) - base
    pool, expanded = reverse_columns(x, prices, fleet_price, fees, max(-1, threshold))
    states = 0
    if threshold >= 0:
        states = reject_better(x, pool, prices, fleet_price, fees, lower - 1)
    return dict(lower=lower, threshold=threshold, expanded=expanded, sets=len(pool), states=states)


def inspect(line: dict, pair: list[dict], data=Path("data")):
    size = int(line["scale"])
    ident = line["instance_id"]
    split = line["split"]
    path = data / "xml" / split / f"n{size}" / f"{ident}_{size:03}.xml"
    raw = path.read_bytes()
    need(hashlib.sha256(raw).hexdigest() == line["xml_sha256"], "XML drift")
    x = read_map(raw, ident, size)
    by = {r["algorithm"]: r for r in pair}
    need(len(pair) == 2 and set(by) == {"exact_dp", "exact_cpsat"}, "Incomplete pair")
    for r in pair:
        need(
            r["instance_id"] == ident and r["input_sha256"] == line["json_sha256"], "Wrong instance"
        )
        z = primal(x, r["routes"], r["objective_int"])
        need((len(r["routes"]) if r["routes"] else None) == r["num_vehicles"], "Fleet mismatch")
        if z is not None:
            for other in pair:
                need(
                    other["best_bound_int"] is None or z >= other["best_bound_int"],
                    "Bound exceeds recalculated cost",
                )
    main = by["exact_dp"]
    out = dict(
        split=split,
        scale=size,
        instance_id=ident,
        primal_checks=sum(r["routes"] is not None for r in pair),
    )
    if main["best_bound_int"] is None:
        return dict(out, lower=None, threshold=None, expanded=None, sets=None, states=None)
    return dict(out, **verify_bound(x, main["metadata"]["proof_data"], main["best_bound_int"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("results/published/exact"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results = []
    with Path("data/manifest.csv").open() as stream:
        manifest = list(csv.DictReader(stream))
    need(len(manifest) == len({r["instance_id"] for r in manifest}) == 144, "Bad manifest")
    for part in ("tune", "test", "standard"):
        path = args.root / part
        buf = (path / "runs.jsonl").read_bytes()
        registered = json.loads((path / "checksums.json").read_text())
        need(hashlib.sha256(buf).hexdigest() == registered["runs.jsonl"], "Changed runs")
        records = [json.loads(s) for s in buf.splitlines()]
        inputs = [r for r in manifest if r["split"] == part]
        need(len(records) == len(inputs) * 2, "Changed run count")
        for info in inputs:
            row = inspect(info, [r for r in records if r["instance_id"] == info["instance_id"]])
            results.append(row)
            print(
                len(results),
                row["instance_id"],
                row["lower"],
                row["expanded"],
                row["sets"],
                row["states"],
                flush=True,
            )
    csv_file = io.StringIO()
    writer = csv.DictWriter(csv_file, fieldnames=list(results[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(results)
    output = args.output or args.root / "reverse.csv"
    actual = csv_file.getvalue().encode()
    if args.check or output.exists():
        need(output.read_bytes() == actual, "Reverse certificate table drift")
    else:
        with output.open("xb") as stream:
            stream.write(actual)


if __name__ == "__main__":
    main()
