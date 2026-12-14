"""One fixed-width R1G3 slot per independent map. No algorithm feedback or resampling."""

import hashlib
import json
import random
from collections.abc import Iterator
from pathlib import Path

from vrptw.core.schema import Customer, Instance

from .sources import STANDARD, instance, require

VERSION = "R1G3"
STREAMS = ("xy", "demand", "windows")
ALLOCATION = {"tune": {"25": 50}, "test": {"10": 20, "25": 20, "50": 20, "100": 20}}
GROUPS = [(part, int(n), count) for part, sizes in ALLOCATION.items() for n, count in sizes.items()]
GROUPS.append(("standard", 100, len(STANDARD)))


def protocol(path: Path) -> dict:
    p: dict = json.loads(path.read_text())
    require(p["version"] == VERSION and p["allocation"] == ALLOCATION, "Wrong release allocation")
    require(p["standard"] == {"100": STANDARD}, "Wrong Solomon list")
    require(
        p["model"]
        == dict(
            objective="min_total_distance",
            distance="round_half_up",
            scale_factor=1,
            travel_time_equals_distance=True,
            closed_start_windows=True,
            depot=[35, 35, 0, 230],
            max_vehicles=25,
            capacity=100,
            service=10,
        ),
        "Wrong study model",
    )
    require(
        p["generation"]
        == dict(
            geometry="grid",
            window="fixed_width",
            attempt_limit=10,
            only_redraw_after="verified_infeasible",
            master_bits=256,
            width=60,
            opening="uniform_integer_inclusive",
            demand_source="R101",
        ),
        "Wrong generation contract",
    )
    return p


def slots(split: str, n: int) -> Iterator[str]:
    if split == "standard" and n == 100:
        yield from STANDARD
        return
    for idx in range(1, ALLOCATION[split][str(n)] + 1):
        # Any exception requires review before this release may advance beyond A01.
        yield f"{VERSION}{split.upper()}{n:03d}{idx:03d}A01"


def draw_seed(root: str, label: str, component: str) -> str:
    return hashlib.sha256(f"{root}|{label}|{component}".encode("ascii")).hexdigest()


def derive(key: bytes, label: str) -> dict[str, str]:
    require(len(key) == 32, "Expected exactly 256 master bits")
    return {name: draw_seed(key.hex(), label, name) for name in STREAMS}


def cell(i: int) -> tuple[range, range]:
    row, col = divmod(i, 10)
    return (
        range(2 + 66 * row // 10, 2 + 66 * (row + 1) // 10),
        range(3 + 75 * col // 10, 3 + 75 * (col + 1) // 10),
    )


def points(rng: random.Random, n: int) -> Iterator[tuple[int, int]]:
    for g in rng.sample(range(100), n):
        xs, ys = cell(g)
        yield rng.choice([(x, y) for x in xs for y in ys if (x, y) != (35, 35)])


def generate(source: Instance, name: str, n: int, seeds: dict[str, str]) -> Instance:
    import math

    require(source.instance_id == "R101" and n in (10, 25, 50, 100), "Bad generator inputs")
    require(set(seeds) == set(STREAMS) and all(len(s) == 64 for s in seeds.values()), "Seed format")
    xy, rq, rw = [random.Random(int(seeds[k], 16)) for k in STREAMS]
    nodes = [source.depot]
    for i, (x, y) in enumerate(points(xy, n), 1):
        q = source.nodes[rq.randrange(1, 101)].demand
        d = math.floor(math.hypot(x - 35, y - 35) + 0.5)
        a = rw.randint(d, 160 - d)
        nodes.append(Customer(i, i, x, y, q, a, a + 60, 10))
    return instance(name, nodes, 25, 100)


def fingerprint(x: Instance) -> str:
    rows = sorted((int(c.x), int(c.y)) for c in x.nodes[1:])
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode("ascii")).hexdigest()
