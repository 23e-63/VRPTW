"""Single-writer, one-map batches for the locked ACO evaluation."""

import ctypes
import json
import math
import os
import platform
import struct
import subprocess
import sys
import time
from collections import Counter
from contextlib import contextmanager
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

from scripts.repair_aco_timing import log, outliers, prepare_config, receipt, resolve
from vrptw.experiment import aco_tuning as aco
from vrptw.experiment.audit import validate_batch_dir
from vrptw.experiment.runner import run_experiment_batch

ROOT = Path("results/evaluation/aco_r1g3")
EXACT = Path("results/published/exact/test")
DATA = Path("data/dataset.yaml")
SCALES = (10, 25, 50, 100)


def require(value, context):
    if not value:
        raise ValueError(f"Evaluation check failed: {context}")


def atomic_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    for i in range(6):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if i == 5:
                raise
            time.sleep(0.1)


def proofs(folder, maps):
    checks = aco.read(folder / "checksums.json")
    for name in (
        "run_meta.json",
        "runs.jsonl",
        "traces.jsonl",
        "reviews.jsonl",
        "recovery.json",
        "runs.csv",
    ):
        require(aco.sha256(folder / name) == checks[name], name)
    meta = aco.read(folder / "run_meta.json")
    require(meta["dataset_sha256"] == aco.sha256(DATA), "exact dataset")
    require(
        {x["instance_id"]: x["sha256"] for x in meta["inputs"]}
        == {m: v["sha256"] for m, v in maps.items()},
        "exact inputs",
    )
    audit = validate_batch_dir(folder)
    require(audit.passed, audit)
    rows = aco.lines(folder / "runs.jsonl")
    require(
        Counter((r["instance_id"], r["algorithm"]) for r in rows)
        == Counter((m, a) for m in maps for a in ("exact_dp", "exact_cpsat")),
        "exact pairs",
    )
    opt = {}
    for r in rows:
        m = r["instance_id"]
        require(r["input_sha256"] == maps[m]["sha256"], m)
        if r["status"] == "OPTIMAL":
            value = r["objective_int"]
            require(value == r["best_bound_int"] and value > 0, m)
            require(opt.setdefault(m, value) == value, f"conflicting proofs {m}")
    for r in rows:
        m = r["instance_id"]
        if m in opt and r["objective_int"] is not None:
            require(r["objective_int"] >= opt[m], m)
    return opt


def pin_performance_core():
    """Pick one logical CPU on an available high-efficiency-class (P) core."""
    if os.name != "nt":
        return None
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetCurrentProcess.restype = ctypes.c_void_p
    proc = ctypes.c_void_p(k.GetCurrentProcess())
    mask, system = ctypes.c_size_t(), ctypes.c_size_t()
    if not k.GetProcessAffinityMask(proc, ctypes.byref(mask), ctypes.byref(system)):
        raise ctypes.WinError(ctypes.get_last_error())
    length = ctypes.c_ulong()
    k.GetSystemCpuSetInformation(None, 0, ctypes.byref(length), None, 0)
    info = ctypes.create_string_buffer(length.value)
    if not k.GetSystemCpuSetInformation(info, length, ctypes.byref(length), None, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    choices = []
    pos = 0
    while pos < length.value:
        size, kind, _, group, cpu, core, _, _, efficiency, _ = struct.unpack_from(
            "<IIIH6B", info, pos
        )
        require(size > 0, "CPU topology")
        if kind == group == 0 and mask.value & (1 << cpu):
            choices.append((-efficiency, core, cpu))
        pos += size
    neg_class, core, cpu = min(choices)
    if not k.SetProcessAffinityMask(proc, ctypes.c_size_t(1 << cpu)):
        raise ctypes.WinError(ctypes.get_last_error())
    return dict(cpu=cpu, core=core, efficiency_class=-neg_class)


@contextmanager
def writer(root, prevent_sleep=True):
    root.mkdir(parents=True, exist_ok=True)
    with (root / "writer.lock").open("a+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            request = ctypes.windll.kernel32.SetThreadExecutionState
            if prevent_sleep and not request(0x80000001):
                raise RuntimeError("Could not prevent idle sleep")
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        inhibitor = None
        if sys.platform == "darwin" and prevent_sleep:
            inhibitor = subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())])
        try:
            yield
        finally:
            if inhibitor is not None:
                inhibitor.terminate()
                inhibitor.wait()
            if os.name == "nt" and prevent_sleep:
                request(0x80000000)


def environment(affinity):
    return dict(
        cpu=platform.processor(),
        platform=platform.platform(),
        affinity=affinity,
        python=sys.version,
        executable=sys.executable,
        packages={k: version(k) for k in ("numpy", "ortools", "matplotlib", "pandas", "PyYAML")},
        git_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        git_dirty=bool(subprocess.check_output(["git", "status", "--porcelain"])),
        threads=1,
        sleep_prevention=os.name == "nt" or sys.platform == "darwin",
    )


def audit_batch(batch, cfg, plan):
    meta = aco.read(batch / "run_meta.json")
    name = cfg["instances"][0]
    expected = json.loads(json.dumps(cfg))
    seeds = cfg["execution"]["stochastic_seeds"]
    for solver in expected["solvers"]:
        solver["seeds"] = seeds
    require(
        meta["batch_id"] == batch.name
        and aco.batch_paths(meta["config"]) == aco.batch_paths(expected),
        batch,
    )
    require([i["sha256"] for i in meta["inputs"]] == [plan["maps"][name]["sha256"]], name)
    rows = aco.checked(batch, plan)
    aco.cube(rows, [name], [s["variant"] for s in cfg["solvers"]], seeds)
    limit = cfg["solvers"][0]["params"]["max_iterations"]
    for r in rows:
        key = r["run_id"]
        require(
            r["scale"] == plan["maps"][name]["scale"] and key.startswith(batch.name + "__"), key
        )
        require(math.isfinite(r["solve_time_sec"]) and r["solve_time_sec"] > 0, key)
        if name in plan["optima"] and r["objective_int"] is not None:
            require(r["objective_int"] >= plan["optima"][name], f"better than proven optimum {key}")
        count = r["metadata"]["attempts"]
        rounds = r["iterations"]
        require(0 <= count - 10 * rounds <= 10 and rounds >= 0, key)
        if r["stop_reason"] == "ITER_LIMIT":
            require(limit is not None, key)
            require(
                rounds == limit and count == 10 * limit and not r["metadata"]["interrupted"], key
            )
        elif limit is not None:
            require(rounds < limit and count <= 10 * limit, key)
    return rows


def run_map(folder, cfg, plan, on_start):
    """Resume only from signed-off batches. Keep partial/rejected trials in place."""
    name = cfg["instances"][0]
    prepare_config(folder, name, cfg)
    marker = folder / "completed" / f"{name}.json"
    if marker.exists():
        batch = resolve(folder, name)
        rows = audit_batch(batch, cfg, plan)
        require(not outliers(rows), batch)
        return batch, rows
    for attempt in range(1, 4):
        key = datetime.now().strftime("%Y%m%d_%H%M%S_%f_") + folder.name + "_" + name
        on_start(key, attempt)
        batch = run_experiment_batch(folder / "configs" / f"{name}.yaml", batch_id=key)
        rows = audit_batch(batch, cfg, plan)
        if gaps := outliers(rows):
            aco.save(folder / "rejected" / f"{key}.json", dict(instance_id=name, outliers=gaps))
            log(f"Timing anomaly {key}: {len(gaps)} runs. Rejected all {len(rows)}.")
            continue
        aco.save(marker, receipt(batch))
        return batch, rows
    raise RuntimeError(f"Three consecutive timing anomalies on {name}. Check power and resume.")
