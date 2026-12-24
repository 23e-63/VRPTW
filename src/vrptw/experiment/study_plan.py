"""Locked two-solver protocol and pairing order. The sealed inputs are not opened here."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import platform
import random
import subprocess
from importlib.metadata import version
from pathlib import Path
from typing import Any

import yaml

from vrptw.core.data_loader import entries, sha256
from vrptw.solvers.exact.integer_routes import DEFAULTS
from vrptw.solvers.exact.oracle import FLAGS, D

from .study_review import CHECK, MAIN, require

LOCK = Path("configs/exact_lock.json")
SCHEDULE = Path("configs/exact_order.csv")
PROTOCOL = Path("configs/protocol.json")
DATA = Path("data/dataset.yaml")
PERF = Path("configs/exact_performance.yaml")
PARTS = ("tune", "test", "standard")
VERSIONS = ("highspy", "ortools", "numpy", "PyYAML")
THREADS = {
    k: "1"
    for k in (
        "OPENBLAS_NUM_THREADS",
        "OMP_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "MKL_NUM_THREADS",
    )
} | {"PYTHONHASHSEED": "0"}
Row = dict[str, Any]


def digest(buf: bytes) -> str:
    return hashlib.sha256(buf).hexdigest()


def encoded(value: Any) -> bytes:
    return (
        json.dumps(
            value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        )
        + "\n"
    ).encode()


def csv_bytes(rows: list[Row]) -> bytes:
    f = io.StringIO()
    writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return f.getvalue().encode()


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def versions() -> Row:
    return {"python": platform.python_version(), **{k: version(k) for k in VERSIONS}}


def source_digests() -> dict[str, str]:
    root = Path("src/vrptw")
    sources = {
        p
        for part in ("solvers", "core", "experiment", "datasets")
        for p in (root / part).rglob("*")
        if p.suffix in (".py", ".cpp")
    }
    sources.update(
        (
            root / "__init__.py",
            root / "cli.py",
            PROTOCOL,
            PERF,
            Path("pyproject.toml"),
            Path("configs/main_benchmark.yaml"),
            Path("data/SHA256SUMS"),
        )
    )
    return {str(p): sha256(p) for p in sorted(sources)}


def schedule(protocol: Row, rows: list[Row], algorithms: Row) -> list[Row]:
    records = []
    for part in PARTS:
        rng = random.Random(protocol["seeds"]["order"])
        blocks = sorted((r for r in rows if r["split"] == part), key=lambda r: r["instance_id"])
        rng.shuffle(blocks)
        seed = protocol["seeds"][part][0]
        for index, row in enumerate(blocks, 1):
            choices = sorted((alg, spec["variant"], seed) for alg, spec in algorithms.items())
            rng.shuffle(choices)
            for pos, (alg, variant, chosen) in enumerate(choices, 1):
                n = row["scale"]
                records.append(
                    dict(
                        split=part,
                        block=index,
                        position=pos,
                        instance_id=row["instance_id"],
                        scale=n,
                        algorithm=alg,
                        variant=variant,
                        seed=chosen,
                        budget_sec=protocol["budget_sec"][str(n)],
                        input_sha256=row["json_sha256"],
                    )
                )
    return records


def plan() -> tuple[Row, list[Row]]:
    p = json.loads(PROTOCOL.read_text())
    c = yaml.safe_load(PERF.read_text())
    primary = c["solvers"][0]
    secondary = c["exact_verifier"]
    require(
        len(c["solvers"]) == 1
        and primary["algorithm"] == MAIN
        and secondary["algorithm"] == CHECK
        and c["execution"]["num_threads"] == 1
        and c["execution"]["deterministic_seeds"] == [p["seeds"]["test"][0]]
        and c["split"] == "test"
        and not c["instances"],
        "Invalid paired study",
    )
    require(
        {str(k): v for k, v in c["time_budget_sec_by_scale"].items()} == p["budget_sec"]
        and [int(k) for k in p["budget_sec"]] == c["scales"],
        "Budget mismatch",
    )
    solvers = {
        MAIN: dict(primary, params={**DEFAULTS, **primary["params"]}),
        CHECK: dict(secondary, params={**secondary["params"], "num_search_workers": 1}),
    }
    order = schedule(p, entries(DATA), solvers)
    require(
        len(order) == 288 and len({(r["instance_id"], r["algorithm"]) for r in order}) == 288,
        "Missing or repeated run",
    )
    config = dict(
        study="R1G3-exact-v1",
        data_commit="fe286fb32432fa231cf03233d00e6c60a25eb4bc",
        dataset_sha256=sha256(DATA.parent / "SHA256SUMS"),
        protocol_sha256=sha256(PROTOCOL),
        order_sha256=digest(csv_bytes(order)),
        versions=versions(),
        parts=list(PARTS),
        threads=1,
        environment=THREADS,
        source_sha256=source_digests(),
        compiler_flags=FLAGS,
        price_scale=D,
        solvers=solvers,
        nominal_runs=len(order),
        maximum_solver_seconds=sum(r["budget_sec"] for r in order),
        random_order_seed=p["seeds"]["order"],
        tuning="fixed_before_tune",
        bounds="integer proof only, gap=(incumbent-bound)/incumbent",
        reference_scope="audit_only_after_both_runs_on_original_standard",
        retries="only_infrastructure_failure_repeat_whole_block_keep_original",
    )
    return config, order


def freeze() -> None:
    require(not LOCK.exists() and not SCHEDULE.exists(), "Refuse a second lock")
    require(
        not Path("data/seeds/test.json").exists() and Path("data/sealed/test.aesgcm").exists(),
        "Lock before release",
    )
    cfg, order = plan()
    require(git("rev-parse", "HEAD") == cfg["data_commit"], "Wrong data revision")
    require(sha256(DATA.parent / "SHA256SUMS") == cfg["dataset_sha256"], "Input drift")
    with SCHEDULE.open("xb") as f:
        f.write(csv_bytes(order))
    with LOCK.open("x") as f:
        f.write(json.dumps(cfg, indent=2, sort_keys=True) + "\n")
    print("Locked", len(order), "runs", sha256(LOCK))


def verify_plan(*, running: bool = False) -> tuple[Row, list[Row]]:
    cfg, order = plan()
    stored = json.loads(LOCK.read_text())
    if not running:
        # Offline audits need the original code hashes, but need not run the optimizer.
        cfg["versions"] = stored["versions"]
    require(
        cfg == stored and csv_bytes(order) == SCHEDULE.read_bytes(), "Changed plan, code or input"
    )
    if running:
        require(all(os.environ.get(k) == v for k, v in THREADS.items()), "Set thread environment")
        require(
            not git("status", "--porcelain", "--", "src", "data", "configs", "pyproject.toml"),
            "Commit the code, config and data before running",
        )
        require(git("show", f"HEAD:{LOCK}") == LOCK.read_text().strip(), "Uncommitted lock")
        require(
            git("merge-base", "--is-ancestor", cfg["data_commit"], "HEAD") == "", "Missing parent"
        )
    return cfg, order
