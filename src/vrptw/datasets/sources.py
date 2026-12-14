"""Read SINTEF's text archive and verify the selected full-length public solutions."""

import hashlib
import json
import math
import re
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

from vrptw.core.data_loader import sha256
from vrptw.core.distance import compute_distance_matrix_int
from vrptw.core.schema import Customer, Instance, QuantizationSpec
from vrptw.core.validator import validate_routes

SPEC = QuantizationSpec()
STANDARD = "R101 R102 R103 R104 R105 R109 R112 R201 R202 R203 R204 R205 R209 R211".split()


def require(condition: object, message: str) -> None:
    if not condition:
        raise ValueError(message)


def digest(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def canonical(obj) -> bytes:
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def put(path: Path, content: bytes) -> None:
    """Create or confirm a byte-identical file. No silent replacement."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        require(path.read_bytes() == content, f"File drift: {path}")
    else:
        with path.open("xb") as f:
            f.write(content)


def instance(name, nodes, k, q) -> Instance:
    points = tuple(nodes)
    return Instance(
        name, len(points) - 1, k, q, SPEC, points, compute_distance_matrix_int(points, SPEC)
    )


def parse(name: str, raw: bytes) -> Instance:
    lines = raw.decode("ascii").splitlines()
    require(lines[0].strip() == name, "Solomon name mismatch")
    k, q = map(int, lines[4].split())
    records = [list(map(int, line.split())) for line in lines[9:] if line.strip()]
    require([r[0] for r in records] == list(range(101)), "Expected full 100-customer data")
    long = name.startswith("R2")
    require((k, q) == (25, 1000 if long else 200), "Source fleet")
    require(records[0] == [0, 35, 35, 0, 0, 1000 if long else 230, 0], "Source depot")
    require(all(len(r) == 7 and r[-1] == 10 and r[3] > 0 for r in records[1:]), "Source customer")
    return instance(name, [Customer(row[0], *row) for row in records], k, q)


def reference(x: Instance, routes: list[list[int]]) -> dict:
    """Recompute unrounded windows independently before using the project's integer validator."""
    report = validate_routes(x, routes)
    require(report.is_feasible, f"Incompatible official route {x.instance_id}: {report.violations}")
    total = 0.0
    for route in routes:
        prev = 0
        t = 0.0
        for j in [*route, 0]:
            u, c = x.nodes[prev], x.nodes[j]
            d = math.hypot(u.x - c.x, u.y - c.y)
            total += d
            start = max(t + d, c.ready_time_int)
            require(start <= c.due_date_int + 1e-9, "Late service in double-precision replay")
            t = start + c.service_time_int
            prev = j
    return dict(
        instance_id=x.instance_id,
        vehicles=len(routes),
        original_distance=f"{total:.2f}",
        integer_upper_bound=report.recomputed_objective_int,
        proof=False,
        routes=routes,
    )


def get_file(pin, folder=None):
    url = pin["url"]
    require(url.startswith("https://www.sintef.no/"), "Unexpected source")
    if folder is not None:
        content = (folder / url.rsplit("/", 1)[1]).read_bytes()
    else:
        with urlopen(url, timeout=60) as response:
            content = response.read()
    require(digest(content) == pin["sha256"], f"Source hash changed: {url}")
    return content


def fetch(root: Path, cache: Path | None = None) -> None:
    """Validate all 23 calibration members. Keep just 14 original texts in this project."""
    pins = json.loads((root / "sources.json").read_text())
    require(list(pins["solutions"]) == STANDARD, "Wrong selection")
    require(
        set(pins["members"]) == {f"R{i}" for i in [*range(101, 113), *range(201, 212)]},
        "Calibration names",
    )
    with ZipFile(BytesIO(get_file(pins["archive"], cache))) as z:
        coords = set()
        for name, h in pins["members"].items():
            raw = z.read("In/" + name.lower() + ".txt")
            require(digest(raw) == h, f"Member hash mismatch: {name}")
            x = parse(name, raw)
            coords.add(tuple((c.x, c.y, c.demand) for c in x.nodes))
            if name in STANDARD:
                put(root / "raw" / "solomon" / (name + ".txt"), raw)
        require(len(coords) == 1, "The 23 published R instances should share a map and demands")
    for name, pin in pins["solutions"].items():
        text = get_file(pin, cache).decode("latin1")
        require(name.lower() in text.splitlines()[0].lower(), "Solution identity")
        routes = [
            list(map(int, row.split(":", 1)[1].split()))
            for row in text.splitlines()
            if re.match(r"\s*route\s+\d+", row, re.I)
        ]
        x = parse(name, (root / "raw" / "solomon" / (name + ".txt")).read_bytes())
        # Only retain solution data, not third-party contact information.
        put(root / "reference" / (name + ".json"), canonical(reference(x, routes)))
    print("Verified archive, 23 member digests, 14 selected original texts and 14 upper bounds.")


def read_standard(root: Path):
    pins = json.loads((root / "sources.json").read_text())
    require(list(pins["solutions"]) == STANDARD, "Wrong auxiliary list")
    originals = {}
    references = {}
    for name in STANDARD:
        src = root / "raw" / "solomon" / (name + ".txt")
        require(sha256(src) == pins["members"][name], f"Drift in source {name}")
        x = originals[name] = parse(name, src.read_bytes())
        path = root / "reference" / (name + ".json")
        ref = json.loads(path.read_text())
        require(
            canonical(reference(x, ref["routes"])) == path.read_bytes(), f"Bad reference {name}"
        )
        references[name] = ref
    return originals, references
