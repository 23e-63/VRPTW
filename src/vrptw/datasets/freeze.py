"""Build and replay an immutable dataset. Hold-out material stays sealed until release."""

from __future__ import annotations

import json
import os
import platform
import secrets
import shutil
import tempfile
from collections import defaultdict
from dataclasses import asdict, replace
from importlib.metadata import version
from pathlib import Path

import yaml

from vrptw.core.data_loader import (
    entries,
    load_processed_instance,
    load_raw_instance,
    processed_bytes,
    sha256,
    xml_bytes,
)
from vrptw.core.validator import validate_routes

from .certify import certify
from .generate import GROUPS, VERSION, derive, fingerprint, generate, protocol, slots
from .quality import csv_bytes, summarize, validate_instance
from .sources import SPEC, canonical, digest, put, read_standard, require

DATA = Path("data")
CONFIG = Path("configs/protocol.json")
PRIVATE = Path(".local/custody") / VERSION


def check_env(p):
    require(platform.python_version() == p["python"], "Use the locked Python for generation")
    for k in ("ortools", "numpy", "pyyaml"):
        require(version(k) == p[k], f"Different {k} version")


def register():
    """Irreversible single draw. The two master keys never enter the published tree."""
    p = protocol(CONFIG)
    check_env(p)
    require(not (DATA / "commitments.json").exists(), "Already registered")
    PRIVATE.mkdir(mode=0o700, parents=True, exist_ok=False)
    keys = {part: secrets.token_bytes(32) for part in ("tune", "test")}
    require(len(set(keys.values())) == 2, "Key collision, stop")
    for name, key in keys.items():
        secret = PRIVATE / (name + ".key")
        put(secret, key)
        secret.chmod(0o400)
    manifest = dict(
        version=VERSION,
        protocol_sha256=sha256(CONFIG),
        sources_sha256=sha256(DATA / "sources.json"),
        commitments={name: digest(k) for name, k in keys.items()},
    )
    path = DATA / "commitments.json"
    put(path, canonical(manifest))
    path.chmod(0o444)
    print("Registered SHA-256 commitments before sampling", sha256(path))


def read_commits(root):
    commit = json.loads((root / "commitments.json").read_text())
    require(
        commit["protocol_sha256"] == sha256(CONFIG) and commit["version"] == VERSION,
        "Registered protocol drift",
    )
    require(commit["sources_sha256"] == sha256(root / "sources.json"), "Changed calibration")
    require(len(set(commit["commitments"].values())) == 2, "Split commitment reuse")
    return commit["commitments"]


def seeds_for(root: Path, split: str, private: Path | None, *, create=False):
    if split == "standard":
        return {}
    commitment = read_commits(root)[split]
    seed_file = root / "seeds" / (split + ".json")
    names = [name for part, n, _ in GROUPS if part == split for name in slots(split, n)]
    if private is not None:
        key = (private / (split + ".key")).read_bytes()
        require(len(key) == 32 and digest(key) == commitment, "Invalid custody key")
        seeds = {name: derive(key, name) for name in names}
        if create:
            put(seed_file, canonical(seeds))
        require(canonical(seeds) == seed_file.read_bytes(), "Seed derivation mismatch")
    rows = json.loads(seed_file.read_text())
    require(
        set(rows) == set(names) and canonical(rows) == seed_file.read_bytes(),
        "Missing or extra substreams",
    )
    return rows


def yaml_bytes(value):
    return yaml.safe_dump(value, sort_keys=False, width=120).encode()


def write_instance(root, split, x, seeds, source_sha, ref, private):
    name = x.instance_id
    n = x.scale
    xml = root / "xml" / split / f"n{n}" / f"{name}_{n:03}.xml"
    dest = root / "processed" / split / f"n{n}" / f"{name}.json"
    put(xml, xml_bytes(x, VERSION))
    parsed = load_raw_instance(xml, SPEC)
    require(parsed == replace(x, source_sha256=sha256(xml)), f"Conversion error {name}")
    put(dest, processed_bytes(parsed))
    meta = dict(
        instance_id=name,
        source="R101" if seeds else name,
        source_sha256=source_sha,
        attempt=1 if seeds else None,
        streams_sha256=digest(canonical(seeds)) if seeds else None,
        map_sha256=fingerprint(x),
        xml_sha256=sha256(xml),
        json_sha256=sha256(dest),
    )
    # Identify the input before looking for feasibility. Never return a replacement.
    try:
        if seeds:
            certificate = certify(x)
            put(private / "certificates" / (name + ".json"), canonical(certificate))
        else:
            certificate = dict(
                method="public_routes", attempts=1, instance_id=name, routes=ref["routes"]
            )
        require(validate_routes(parsed, certificate["routes"]).is_feasible, f"Certificate {name}")
    except Exception as error:
        put(private / "failures" / (name + ".json"), canonical(dict(meta, reason=str(error))))
        raise
    return dict(
        meta,
        method=certificate["method"],
        witness_attempts=certificate["attempts"],
        witness_sha256=digest(canonical(certificate)),
    )


def assemble(root: Path, private: Path):
    p = protocol(CONFIG)
    check_env(p)
    read_commits(root)
    standard, refs = read_standard(root)
    parts = []
    manifest = []
    used = set()
    groups = defaultdict(list)
    for split, n, count in GROUPS:
        seeds = seeds_for(root, split, private, create=True)
        rows = []
        for name in slots(split, n):
            if split == "standard":
                x = standard[name]
            else:
                for key in seeds[name].values():
                    require(key not in used, "Substream collision")
                    used.add(key)
                x = generate(standard["R101"], name, n, seeds[name])
            groups[split, n].append(x)
            validate_instance(x, split, n, {c.demand for c in standard["R101"].nodes[1:]})
            src = root / "raw" / "solomon" / ((name if split == "standard" else "R101") + ".txt")
            row = write_instance(
                root, split, x, seeds.get(name), sha256(src), refs.get(name), private
            )
            rows.append(row)
            manifest.append(dict(split=split, scale=n, **row))
        path = root / "manifests" / f"{split}-{n:03}.yaml"
        require(len(rows) == count, "Wrong sample count")
        put(path, yaml_bytes(rows))
        parts.append(dict(split=split, scale=n, count=count, sha256=sha256(path)))
    require(len(used) == 390, "Expected 390 independent streams")
    put(
        root / "dataset.yaml",
        yaml_bytes(dict(version=VERSION, quantization=asdict(SPEC), partitions=parts)),
    )
    put(root / "manifest.csv", csv_bytes(manifest))
    put(
        root / "reference" / "upper_bounds.csv",
        csv_bytes([{k: v for k, v in ref.items() if k != "routes"} for ref in refs.values()]),
    )
    stats, quality = summarize(groups, standard, p["diagnostics"])
    put(root / "quality.csv", stats)
    put(root / "quality.json", quality)
    print("Constructed all 144 rows. Quality alerts:", json.loads(quality)["warnings"])


def check_map(root, row, expected, seeds, ref, demands, private):
    name = row["instance_id"]
    xml, dest = row["xml"], row["processed"]
    raw = load_raw_instance(xml, SPEC)
    x = load_processed_instance(dest)
    require(x == raw == replace(expected, source_sha256=sha256(xml)), f"Input fidelity {name}")
    require(
        row["xml_sha256"] == x.source_sha256 and row["json_sha256"] == sha256(dest), f"Hash {name}"
    )
    require(
        xml_bytes(expected, VERSION) == xml.read_bytes()
        and processed_bytes(x) == dest.read_bytes(),
        f"Non-reproducible bytes {name}",
    )
    validate_instance(x, row["split"], row["scale"], demands)
    require(fingerprint(x) == row["map_sha256"], f"Map identity {name}")
    if seeds:
        require(
            row["attempt"] == 1
            and row["source"] == "R101"
            and row["streams_sha256"] == digest(canonical(seeds)),
            f"Randomness {name}",
        )
        # The replay may construct a different valid cover if the fallback is time-limited.
        cert = certify(x)
        if private is not None:
            stored = json.loads((private / "certificates" / (name + ".json")).read_text())
            require(validate_routes(x, stored["routes"]).is_feasible, f"Stored witness {name}")
            cert = stored
    else:
        require(
            row["source"] == name and row["attempt"] is None and row["streams_sha256"] is None,
            "Invalid original provenance",
        )
        cert = dict(method="public_routes", attempts=1, instance_id=name, routes=ref["routes"])
    require(
        sha256(root / "raw" / "solomon" / (row["source"] + ".txt")) == row["source_sha256"],
        "Unexpected original text",
    )
    require(
        cert["instance_id"] == name
        and cert["method"] == row["method"]
        and cert["attempts"] == row["witness_attempts"]
        and digest(canonical(cert)) == row["witness_sha256"],
        f"Witness drift {name}",
    )
    return x


def replay(root: Path, private: Path | None = None, public_only: bool = False):
    """Rebuild each published input from its own seeds, never reading solver logs."""
    p = protocol(CONFIG)
    read_commits(root)
    standard, refs = read_standard(root)
    demands = {c.demand for c in standard["R101"].nodes[1:]}
    cfg = root / "dataset.yaml"
    require(yaml.safe_load(cfg.read_text())["version"] == VERSION, "Identity")
    rows = entries(cfg)
    expected = [(s, n, key) for s, n, _ in GROUPS for key in slots(s, n)]
    require(
        [(r["split"], r["scale"], r["instance_id"]) for r in rows] == expected,
        "Slot order or count",
    )
    manifest = []
    groups = defaultdict(list)
    stream_ids = set()
    maps = set()
    seeds = {}
    for split, _n, _key in expected:
        if split not in seeds and not (public_only and split == "test"):
            seeds[split] = seeds_for(root, split, private)
    for row in rows:
        manifest.append({k: v for k, v in row.items() if k not in ("xml", "processed")})
        split, name, n = row["split"], row["instance_id"], row["scale"]
        if split != "standard":
            require(row["map_sha256"] not in maps, "Identical map")
            maps.add(row["map_sha256"])
        if public_only and split == "test":
            continue
        keys = seeds[split].get(name)
        if keys:
            for k in keys.values():
                require(k not in stream_ids, "Repeated RNG stream")
                stream_ids.add(k)
            expected_map = generate(standard["R101"], name, n, keys)
        else:
            expected_map = standard[name]
        x = check_map(root, row, expected_map, keys, refs.get(name), demands, private)
        groups[split, n].append(x)
    ordered = [dict(split=r.pop("split"), scale=r.pop("scale"), **r) for r in manifest]
    require(csv_bytes(ordered) == (root / "manifest.csv").read_bytes(), "Combined inventory")
    require(len(maps) == 130 and len(stream_ids) == (150 if public_only else 390), "Population")
    require(
        len({fingerprint(v) for v in standard.values()}) == 1
        and fingerprint(standard["R101"]) not in maps,
        "Unexpected shared maps",
    )
    require(
        (root / "reference" / "upper_bounds.csv").read_bytes()
        == csv_bytes(
            [{k: v for k, v in reference.items() if k != "routes"} for reference in refs.values()]
        ),
        "Wrong public bounds",
    )
    if not public_only:
        stats, quality = summarize(groups, standard, p["diagnostics"])
        require(
            stats == (root / "quality.csv").read_bytes()
            and quality == (root / "quality.json").read_bytes(),
            "Statistics drift",
        )
    return sum(len(group) for group in groups.values())


def withheld(key: str) -> bool:
    return key.startswith(("xml/test/", "processed/test/")) or key in (
        "seeds/test.json",
        "quality.csv",
        "quality.json",
    )


def inventory(root: Path):
    return {
        p.relative_to(root).as_posix(): sha256(p)
        for p in sorted(root.rglob("*"))
        if p.is_file()
        and p.name not in ("SHA256SUMS", "README.md", ".DS_Store")
        and "sealed" not in p.relative_to(root).parts
    }


def verify_hashes(root: Path, public_only: bool = False):
    records = (root / "SHA256SUMS").read_text().splitlines()
    expected = {k: h for h, k in (line.split("  ", 1) for line in records)}
    require(len(records) == len(expected) > 0, "Checksum format")
    if public_only:
        expected = {k: v for k, v in expected.items() if not withheld(k)}
        require(
            sha256(root / "sealed" / "test.aesgcm")
            == (root / "sealed" / "SHA256SUMS").read_text().split()[0],
            "Sealed payload mismatch",
        )
    current = inventory(root)
    diff = {p for p in current.keys() | expected.keys() if current.get(p) != expected.get(p)}
    require(not diff, f"Inventory differences: {sorted(diff)[:4]}")
    return current


def seal(root: Path, private: Path):
    """Authenticate the compressed held-out files with their already frozen manifest."""
    import io
    from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    files = inventory(root)
    put(root / "SHA256SUMS", "".join(f"{v}  {k}\n" for k, v in files.items()).encode())
    verify_hashes(root)
    buf = io.BytesIO()
    with ZipFile(buf, "w") as z:
        for name in files:
            if withheld(name):
                z.writestr(ZipInfo(name), (root / name).read_bytes(), compress_type=ZIP_DEFLATED)
    nonce = os.urandom(12)
    key = AESGCM.generate_key(bit_length=256)
    aad = (root / "SHA256SUMS").read_bytes()
    crypt = nonce + AESGCM(key).encrypt(nonce, buf.getvalue(), aad)
    require(AESGCM(key).decrypt(crypt[:12], crypt[12:], aad) == buf.getvalue(), "Escrow failure")
    put(private / "seal.key", key)
    (private / "seal.key").chmod(0o400)
    put(root / "sealed" / "test.aesgcm", crypt)
    put(root / "sealed" / "SHA256SUMS", f"{digest(crypt)}  test.aesgcm\n".encode())
    # Remove only the files just created, with two verified private copies.
    for k, h in files.items():
        if withheld(k):
            put(private / "frozen" / k, (root / k).read_bytes())
            require(h == sha256(private / "frozen" / k) == sha256(root / k), "Backup drift")
            (root / k).unlink()
    verify_hashes(root, True)


def open_copy(root: Path, dest: Path, private: Path):
    """Read sealed files into a new location. Do not extract user-defined archive paths."""
    from io import BytesIO
    from zipfile import ZipFile

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    verify_hashes(root, True)
    aad = (root / "SHA256SUMS").read_bytes()
    crypt = (root / "sealed" / "test.aesgcm").read_bytes()
    key = (private / "seal.key").read_bytes()
    payload = AESGCM(key).decrypt(crypt[:12], crypt[12:], aad)
    shutil.copytree(root, dest)
    with ZipFile(BytesIO(payload)) as z:
        require(len(z.namelist()) == len(set(z.namelist())) == 163, "Bad test package size")
        for k in z.namelist():
            require(
                withheld(k) and ".." not in Path(k).parts and not Path(k).is_absolute(), "Bad entry"
            )
            put(dest / k, z.read(k))
    verify_hashes(dest)
    require(replay(dest, private) == 144, "Incomplete independent reconstruction")


def build():
    require(not (DATA / "dataset.yaml").exists(), "Refusing to replace a frozen study")
    assemble(DATA, PRIVATE)
    require(replay(DATA, PRIVATE) == 144, "Pre-freeze reconstruction failed")
    seal(DATA, PRIVATE)
    verify_sealed()


def verify_sealed():
    with tempfile.TemporaryDirectory() as tmp:
        open_copy(DATA, Path(tmp) / "data", PRIVATE)
    print("Sealed replay verified all 144 inputs with registered keys.")


def release():
    """Release exactly the same inputs after the algorithm lock has been committed."""
    import subprocess

    lock = Path("configs/exact_lock.json")
    require(
        lock.is_file()
        and json.loads(lock.read_text())["dataset_sha256"] == sha256(DATA / "SHA256SUMS"),
        "Missing or incompatible algorithm freeze",
    )
    require(
        subprocess.check_output(["git", "show", "HEAD:configs/exact_lock.json"])
        == lock.read_bytes(),
        "Commit the solver lock before opening the test set",
    )
    require(
        not subprocess.check_output(
            ["git", "status", "--porcelain", "--", "src", "configs", "data"]
        ),
        "Unexpected input or code changes",
    )
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "data"
        open_copy(DATA, dest, PRIVATE)
        for name in inventory(dest):
            if withheld(name):
                put(DATA / name, (dest / name).read_bytes())
    verify_hashes(DATA)
    print("Published the original hold-out with reproducible component seeds, no master keys.")


def verify():
    public_only = (DATA / "sealed" / "test.aesgcm").exists() and not (
        DATA / "seeds" / "test.json"
    ).exists()
    verify_hashes(DATA, public_only)
    count = replay(DATA, public_only=public_only)
    require(count == (64 if public_only else 144), "Incomplete replay")
    print("Verified", count, "published instances.", "80 sealed." if public_only else "All public.")
