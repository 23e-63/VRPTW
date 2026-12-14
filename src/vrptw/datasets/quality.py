"""Independent data invariants and pre-registered descriptive checks."""

import io
import math
import statistics as st
from collections import Counter, defaultdict
from csv import DictWriter

from vrptw.core.schema import Customer, Instance

from .generate import cell
from .sources import canonical, require

CELLS = {(x, y): g for g in range(100) for x in cell(g)[0] for y in cell(g)[1]}


def direct_distance(u: Customer, v: Customer) -> int:
    # Independent integer threshold test, no shared matrix builder.
    square = (int(u.x) - int(v.x)) ** 2 + (int(u.y) - int(v.y)) ** 2
    low = math.isqrt(square)
    return low + int(4 * square >= (2 * low + 1) ** 2)


def validate_instance(x: Instance, split: str, n: int, demands: set[int]) -> None:
    random = split in ("test", "tune")
    require(random or split == "standard", "Unknown split")
    long = not random and x.instance_id.startswith("R2")
    horizon = 1000 if long else 230
    q = 100 if random else (1000 if long else 200)
    require(
        (x.scale, x.num_customers, x.max_vehicles, x.vehicle_capacity) == (n, n, 25, q),
        "Fleet or size",
    )
    require(x.depot == Customer(0, 0, 35, 35, 0, 0, horizon, 0), "Depot")
    nodes = x.nodes
    coords = {(c.x, c.y) for c in nodes}
    require(len(coords) == n + 1, "Duplicate point")
    require(
        all(int(c.x) == c.x and int(c.y) == c.y and (c.x, c.y) in CELLS for c in nodes),
        "Coordinates",
    )
    if random:
        require(len({CELLS[int(c.x), int(c.y)] for c in nodes[1:]}) == n, "Grid reuse")
    d = x.distance_matrix_int
    require(len(d) == n + 1 and all(len(row) == n + 1 for row in d), "Matrix dimensions")
    for i, c in enumerate(nodes):
        require(c.index == c.raw_id == i, "Non-consecutive IDs")
        for j, v in enumerate(nodes):
            require(
                type(d[i][j]) is int and d[i][j] == d[j][i] == direct_distance(c, v),
                "Arc or travel time mismatch",
            )
        if i:
            a, b = c.ready_time_int, c.due_date_int
            require(
                c.service_time_int == 10 and c.demand in demands and 0 < c.demand <= q,
                "Service or demand",
            )
            require(
                0 <= a <= b <= horizon and max(a, d[0][i]) <= min(b, horizon - 10 - d[i][0]),
                "Invalid window",
            )
            if random:
                require(b - a == 60 and d[0][i] <= a <= 160 - d[0][i], "Illegal opening or width")


def no_overlap(maps: dict[str, Instance]) -> None:
    """Compare point sets, including containment of smaller maps in a larger one."""
    seen: dict[str, frozenset[tuple[float, float]]] = {}
    for key, x in maps.items():
        points = frozenset((p.x, p.y) for p in x.nodes[1:])
        for label, old in seen.items():
            require(
                not (points <= old or old <= points), f"Duplicate or nested maps: {key}, {label}"
            )
        seen[key] = points


def edf_delta(a: list[int], b: list[int]) -> float:
    ca, cb = Counter(a), Counter(b)
    na = nb = 0
    delta = 0.0
    for i in sorted(ca.keys() | cb.keys()):
        na += ca[i]
        nb += cb[i]
        delta = max(delta, abs(na / len(a) - nb / len(b)))
    return delta


def metrics(x: Instance) -> dict[str, float]:
    h = x.depot.due_date_int
    d = x.distance_matrix_int
    ids = range(1, x.scale + 1)
    a = [max(c.ready_time_int, d[0][i]) for i, c in enumerate(x.nodes)]
    b = [min(c.due_date_int, h - c.service_time_int - d[i][0]) for i, c in enumerate(x.nodes)]
    width = [(b[i] - a[i]) / (h - 10 - 2 * d[0][i]) for i in ids]
    center = [((a[i] + b[i]) / 2 - d[0][i]) / (h - 10 - 2 * d[0][i]) for i in ids]
    possible = sum(
        a[i] + 10 + d[i][j] <= b[j] and x.nodes[i].demand + x.nodes[j].demand <= x.vehicle_capacity
        for i in ids
        for j in ids
        if i != j
    )
    demands = [c.demand for c in x.nodes[1:]]
    radial = list(d[0][1:])
    nearest = [min(d[i][j] for j in ids if j != i) for i in ids]
    return dict(
        demand=st.mean(demands),
        radius=st.mean(radial),
        nearest=st.mean(nearest),
        load=sum(demands) / x.vehicle_capacity,
        effective=st.mean(width),
        center=st.mean(center),
        center_sd=st.pstdev(center),
        pair_rate=possible / (x.scale * (x.scale - 1)),
        radius_effective_corr=st.correlation(radial, width)
        if len(set(width)) > 1 and len(set(radial)) > 1
        else 0.0,
    )


def csv_bytes(rows: list[dict]) -> bytes:
    buf = io.StringIO()
    w = DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode()


def quantile(vec: list[float], p: float) -> float:
    a = sorted(vec)
    x = (len(a) - 1) * p
    k = int(x)
    return a[k] + (x - k) * (a[math.ceil(x)] - a[k])


def summarize(groups, standards, limits):
    ref = metrics(standards["R109"])
    source = [c.demand for c in standards["R101"].nodes[1:]]
    observed = defaultdict(list)
    maps = {}
    rows = []
    warnings = []
    for (split, n), instances in groups.items():
        if split == "standard":
            continue
        per_map = []
        for x in instances:
            maps[x.instance_id] = x
            observed[split].extend(c.demand for c in x.nodes[1:])
            per_map.append(metrics(x))
        for name in per_map[0]:
            values = [r[name] for r in per_map]
            avg = st.mean(values)
            rows.append(
                dict(
                    split=split,
                    n=n,
                    maps=len(values),
                    metric=name,
                    mean=round(avg, 8),
                    sd=round(st.stdev(values), 8),
                    p10=round(quantile(values, 0.1), 8),
                    p50=round(quantile(values, 0.5), 8),
                    p90=round(quantile(values, 0.9), 8),
                )
            )
            if n == 100:
                if (
                    name in ("radius", "nearest")
                    and abs(avg / ref[name] - 1) > limits["relative_radius_nn_n100"]
                ):
                    warnings.append(f"{split}/{n}/{name}")
                if (
                    name in ("effective", "pair_rate")
                    and abs(avg - ref[name]) > limits["abs_effective_width_arcs_n100"]
                ):
                    warnings.append(f"{split}/{n}/{name}")
    no_overlap(maps)
    delta = {split: edf_delta(vec, source) for split, vec in observed.items()}
    for split, value in delta.items():
        if value > limits["abs_demand_cdf"]:
            warnings.append(f"{split}/demand")
    report = dict(
        demand_cdf_max={k: round(v, 8) for k, v in delta.items()},
        r109={k: round(v, 8) for k, v in ref.items()},
        warnings=warnings,
        random_maps=len(maps),
        comparisons=math.comb(len(maps), 2),
        duplicates=0,
        subsets=0,
        customer_counts={k: len(v) for k, v in observed.items()},
        standard_map_count=1,
        standard_scope="descriptive_only",
    )
    return csv_bytes(rows), canonical(report)
