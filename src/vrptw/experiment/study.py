"""One serial, resumable, paired exact-verification study, with no best-of reruns."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import platform
import resource
import subprocess
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from itertools import groupby
from pathlib import Path
from time import perf_counter

from vrptw.core.data_loader import entries, load_processed_instance, load_raw_instance, sha256
from vrptw.core.route_audit import audit_routes
from vrptw.core.schema import Instance, QuantizationSpec

from .audit import validate_batch_dir
from .runner import execute
from .study_plan import (
    DATA,
    LOCK,
    PARTS,
    Row,
    csv_bytes,
    encoded,
    freeze,
    git,
    verify_plan,
)
from .study_review import CHECK, MAIN, audit_observation, gap, inspect_pair, require


def utc() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def store(path: Path, content: bytes) -> None:
    """Create an immutable file, or verify its exact bytes after a restart."""
    if path.exists():
        require(path.read_bytes() == content, f"Refuse to replace {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".partial")
    if temp.exists():
        temp.rename(temp.with_name(temp.name + "." + str(temp.stat().st_mtime_ns)))
    with temp.open("xb") as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    temp.replace(path)


def read_inputs(split: str) -> tuple[dict[str, Instance], list[Row]]:
    dataset = {}
    files = []
    for item in entries(DATA, split):
        path = item["processed"]
        require(
            sha256(path) == item["json_sha256"] and sha256(item["xml"]) == item["xml_sha256"],
            "Input drift",
        )
        x = load_processed_instance(path)
        require(x == load_raw_instance(item["xml"], QuantizationSpec()), "XML/JSON conflict")
        require(x.instance_id == item["instance_id"] and x.scale == item["scale"], "Incorrect ID")
        dataset[x.instance_id] = x
        files.append(
            dict(
                instance_id=x.instance_id,
                scale=x.scale,
                sha256=sha256(path),
                path=str(path.relative_to(Path.cwd())),
            )
        )
    return dataset, files


def reference(x: Instance, part: str) -> int | None:
    if part != "standard":
        return None
    row = json.loads((DATA.parent / "reference" / f"{x.instance_id}.json").read_text())
    require(row["instance_id"] == x.instance_id and row["proof"] is False, "Invalid reference")
    audit_routes(x, row["routes"], row["integer_upper_bound"])
    return int(row["integer_upper_bound"])


def identity(config: Row, spec: Row) -> Row:
    key = "__".join(
        str(v)
        for v in (
            config["study"],
            spec["split"],
            spec["instance_id"],
            spec["algorithm"],
            spec["variant"],
            "s" + str(spec["seed"]),
        )
    )
    version = config["versions"]["highspy" if spec["algorithm"] == MAIN else "ortools"]
    return dict(
        spec,
        run_id=key,
        threads=1,
        repeat_idx=0,
        solver_version=(
            "integer-routes-v1 / HiGHS " if spec["algorithm"] == MAIN else "OR-Tools CP-SAT "
        )
        + version,
        parameters=config["solvers"][spec["algorithm"]]["params"],
    )


def observe(x: Instance, spec: Row, config: Row) -> tuple[Row, list[Row]]:
    meta = identity(config, spec)
    started = utc()
    load = os.getloadavg()
    result, events = execute(
        x, config["solvers"][spec["algorithm"]], spec["seed"], spec["budget_sec"]
    )
    require(
        result["algorithm"] == spec["algorithm"] and result["variant"] == spec["variant"],
        "Solver identity",
    )
    record = dict(
        result,
        **meta,
        optimal=result["status"] == "OPTIMAL",
        gap=gap(result["objective_int"], result["best_bound_int"]),
        first_feasible_sec=result["metadata"]["first_feasible_sec"],
        overrun_sec=max(0.0, result["solve_time_sec"] - spec["budget_sec"]),
        started_utc=started,
        finished_utc=utc(),
        loadavg_1_5_15=load,
        process_peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        * (1 if sys.platform == "darwin" else 1024),
    )
    trace = [dict(asdict(e), run_id=record["run_id"]) for e in events]
    audit_observation(x, record, trace)
    return record, trace


def blocks(order: list[Row], part: str) -> list[list[Row]]:
    output = [
        list(rows)
        for _, rows in groupby(
            (row for row in order if row["split"] == part), key=lambda row: row["block"]
        )
    ]
    require(
        all(
            len(b) == 2
            and {r["algorithm"] for r in b} == {MAIN, CHECK}
            and len({r["instance_id"] for r in b}) == 1
            for b in output
        ),
        "Schedule is not paired",
    )
    return output


def header(config: Row, files: list[Row], part: str, cpu: str, ram: int, physical: int) -> Row:
    hardware = dict(
        architecture=platform.machine(),
        cpu=cpu,
        ram_gib=ram,
        physical_cores=physical,
        logical_cores=os.cpu_count(),
        os=platform.system(),
        os_release=platform.release(),
        macos=platform.mac_ver()[0],
        compiler=subprocess.check_output(["c++", "--version"], text=True).splitlines()[0],
    )
    return dict(
        batch_id=config["study"] + "-" + part,
        experiment_name="exact_study",
        inputs=files,
        dataset_sha256=sha256(DATA),
        inventory_sha256=config["dataset_sha256"],
        lock_sha256=sha256(LOCK),
        git_commit=git("rev-parse", "HEAD"),
        git_dirty=bool(git("status", "--porcelain")),
        num_threads=1,
        hardware=hardware,
        source_sha256=config["source_sha256"],
        versions=config["versions"],
        config=dict(split=part, solvers=config["solvers"], environment=config["environment"]),
    )


def expected(rows: list[Row], specs: list[Row], config: Row) -> None:
    require(len(rows) == len(specs), "Row count mismatch")
    for actual, planned in zip(rows, specs, strict=True):
        require(
            all(actual[k] == v for k, v in identity(config, planned).items()),
            "Unexpected run order or configuration",
        )


def check_pair(x: Instance, record: Row, specs: list[Row], config: Row, *, prove: bool) -> Row:
    rows = record["runs"]
    expected(rows, specs, config)
    traces = record["traces"]
    ids = {r["run_id"] for r in rows}
    require(all(t["run_id"] in ids for t in traces), "Orphan trace")
    for row in rows:
        audit_observation(x, row, [t for t in traces if t["run_id"] == row["run_id"]])
    return inspect_pair(x, rows, reference(x, specs[0]["split"]), prove=prove)


def solve_block(x: Instance, folder: Path, specs: list[Row], config: Row) -> Row:
    """Do not rerun completed timeouts. Keep a partial infrastructure attempt in place."""
    folder.mkdir(parents=True, exist_ok=True)
    done = folder / "complete.json"
    if done.exists():
        saved: Row = json.loads(done.read_text())
        check_pair(x, saved, specs, config, prove=False)
        return saved
    attempts = sorted(folder.glob("try-*"))
    for attempt in attempts:
        if (attempt / "2.json").is_file():
            # Both timed runs survived the interruption. Never re-solve due to an audit error.
            break
    else:
        attempt = folder / f"try-{len(attempts) + 1:03d}"
        attempt.mkdir()
        store(attempt / "start.json", encoded(dict(started=utc(), specs=specs)))
        for spec in specs:
            print(
                utc(),
                "start",
                spec["split"],
                spec["block"],
                x.instance_id,
                spec["algorithm"],
                flush=True,
            )
            row, trace = observe(x, spec, config)
            store(attempt / f"{spec['position']}.json", encoded(dict(row=row, trace=trace)))
            print(
                utc(),
                "finish",
                spec["algorithm"],
                row["status"],
                row["stop_reason"],
                row["best_bound_int"],
                row["objective_int"],
                round(row["solve_time_sec"], 3),
                flush=True,
            )
    outputs = [json.loads((attempt / f"{i}.json").read_text()) for i in (1, 2)]
    saved = dict(
        runs=[r["row"] for r in outputs],
        traces=[t for r in outputs for t in r["trace"]],
        attempt=attempt.name,
        interrupted=[f.name for f in attempts if f != attempt],
    )
    saved["review"] = check_pair(x, saved, specs, config, prove=True)
    store(done, encoded(saved))
    print(
        utc(),
        "review",
        x.instance_id,
        saved["review"]["proof"],
        saved["review"]["comparison"],
        flush=True,
    )
    return saved


def flattened(rows: list[Row]) -> list[Row]:
    keys = (
        "run_id",
        "block",
        "position",
        "split",
        "scale",
        "instance_id",
        "algorithm",
        "variant",
        "seed",
        "budget_sec",
        "status",
        "stop_reason",
        "optimal",
        "objective_int",
        "best_bound_int",
        "gap",
        "num_vehicles",
        "first_feasible_sec",
        "solve_time_sec",
        "overrun_sec",
        "solver_version",
        "threads",
        "input_sha256",
    )
    return [
        dict({k: r[k] for k in keys}, routes=json.dumps(r["routes"], separators=(",", ":")))
        for r in rows
    ]


def save_batch(path: Path, all_blocks: list[Row]) -> None:
    runs = [r for b in all_blocks for r in b["runs"]]
    traces = [t for b in all_blocks for t in b["traces"]]
    reviews = [b["review"] for b in all_blocks]
    for key, rows in (("runs", runs), ("traces", traces), ("reviews", reviews)):
        store(path / (key + ".jsonl"), b"".join(map(encoded, rows)))
    store(path / "runs.csv", csv_bytes(flattened(runs)))
    store(
        path / "recovery.json",
        encoded(
            [
                dict(
                    instance_id=b["runs"][0]["instance_id"],
                    attempt=b["attempt"],
                    interrupted=b["interrupted"],
                )
                for b in all_blocks
            ]
        ),
    )
    # Keep interrupted writes for diagnosis without mistaking them for published logs.
    names = (
        "run_meta.json",
        "runs.csv",
        "runs.jsonl",
        "traces.jsonl",
        "reviews.jsonl",
        "recovery.json",
    )
    sums = {name: sha256(path / name) for name in names if (path / name).is_file()}
    store(path / "checksums.json", encoded(sums))


def check_recovery(records: list[Row], specs: list[list[Row]]) -> None:
    require(len(records) == len(specs), "Missing recovery record")
    for record, block in zip(records, specs, strict=True):
        prev = record["interrupted"]
        require(
            record["instance_id"] == block[0]["instance_id"]
            and prev == [f"try-{i + 1:03d}" for i in range(len(prev))]
            and record["attempt"] == f"try-{len(prev) + 1:03d}",
            "Invalid recovery sequence",
        )


def audit(path: Path, config: Row, order: list[Row], part: str, *, prove: bool) -> None:
    meta = json.loads((path / "run_meta.json").read_text())
    instances, files = read_inputs(part)
    require(
        meta["inputs"] == files
        and meta["dataset_sha256"] == sha256(DATA)
        and meta["batch_id"] == config["study"] + "-" + part
        and meta["experiment_name"] == "exact_study"
        and meta["lock_sha256"] == sha256(LOCK)
        and meta["inventory_sha256"] == config["dataset_sha256"]
        and meta["source_sha256"] == config["source_sha256"]
        and meta["versions"] == config["versions"]
        and meta["config"]
        == dict(split=part, solvers=config["solvers"], environment=config["environment"])
        and meta["num_threads"] == 1
        and not meta["git_dirty"],
        "Unexpected batch metadata",
    )
    hashes = json.loads((path / "checksums.json").read_text())
    require(
        set(hashes)
        == {
            "run_meta.json",
            "runs.csv",
            "runs.jsonl",
            "traces.jsonl",
            "reviews.jsonl",
            "recovery.json",
        },
        "Unexpected batch inventory",
    )
    require(all(sha256(path / k) == h for k, h in hashes.items()), "Modified batch")
    require(validate_batch_dir(path).passed, "Legacy feasibility audit failed")

    def lines(name: str) -> list[Row]:
        return [json.loads(line) for line in (path / name).read_text().splitlines()]

    runs, traces, reviews = lines("runs.jsonl"), lines("traces.jsonl"), lines("reviews.jsonl")
    specs = blocks(order, part)
    check_recovery(json.loads((path / "recovery.json").read_text()), specs)
    expected(runs, [r for b in specs for r in b], config)
    require(
        csv_bytes(flattened(runs)) == (path / "runs.csv").read_bytes(), "Tabulated run mismatch"
    )
    require(len(runs) == 2 * len(reviews) and len(reviews) == len(instances), "Unbalanced rows")
    for i, b in enumerate(specs):
        x = instances[b[0]["instance_id"]]
        pair = runs[2 * i : 2 * i + 2]
        ids = {r["run_id"] for r in pair}
        value = check_pair(
            x,
            dict(runs=pair, traces=[t for t in traces if t["run_id"] in ids]),
            b,
            config,
            prove=prove,
        )
        require(
            all(v == reviews[i][k] for k, v in value.items()),
            f"Non-reproducible review {x.instance_id}",
        )
    print(
        utc(),
        part,
        "verified",
        len(runs),
        "runs",
        len(traces),
        "trace points",
        "with proof replay" if prove else "plus preserved reviews",
        flush=True,
    )


def run(root: Path, part: str, cpu: str, ram: int, physical: int) -> None:
    config, order = verify_plan(running=True)
    require(not git("status", "--porcelain"), "Run in a clean tree")
    require(cpu and ram > 0 and physical > 0, "Record the hardware")
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".running").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for earlier in PARTS[: PARTS.index(part)]:
            audit(root / earlier, config, order, earlier, prove=False)
        inputs, files = read_inputs(part)
        path = root / part
        store(path / "run_meta.json", encoded(header(config, files, part, cpu, ram, physical)))
        start = perf_counter()
        results = []
        for specs in blocks(order, part):
            first = specs[0]
            folder = root / "work" / part / f"{first['block']:03d}-{first['instance_id']}"
            results.append(solve_block(inputs[first["instance_id"]], folder, specs, config))
        save_batch(path, results)
        audit(path, config, order, part, prove=False)
        print(
            utc(), "finished", part, "in", round(perf_counter() - start, 3), "seconds", flush=True
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("lock")
    start = sub.add_parser("run")
    start.add_argument("part", choices=PARTS)
    start.add_argument("--root", type=Path, required=True)
    start.add_argument("--cpu", required=True)
    start.add_argument("--ram-gib", type=int, required=True)
    start.add_argument("--physical-cores", type=int, required=True)
    review = sub.add_parser("audit")
    review.add_argument("--root", type=Path, required=True)
    review.add_argument("--part", choices=PARTS)
    review.add_argument("--skip-proof-replay", action="store_true")
    args = parser.parse_args()
    if args.action == "lock":
        freeze()
    elif args.action == "run":
        run(args.root, args.part, args.cpu, args.ram_gib, args.physical_cores)
    else:
        config, order = verify_plan()
        for part in [args.part] if args.part else PARTS:
            audit(args.root / part, config, order, part, prove=not args.skip_proof_replay)


if __name__ == "__main__":
    main()
