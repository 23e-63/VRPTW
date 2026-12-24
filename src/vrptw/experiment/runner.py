"""Shared batch execution. Only solver-specific work is timed."""

import platform
import subprocess
import sys
from dataclasses import asdict
from datetime import datetime
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from typing import Any

import yaml

from vrptw.core.data_loader import entries, load_dataset_config, load_processed_instance, sha256
from vrptw.core.schema import Instance, TracePoint
from vrptw.core.validator import validate_routes
from vrptw.solvers.registry import get_solver

from .logger import BatchLogger


def _git(*args: str) -> str | None:
    try:
        return subprocess.check_output(["git", *args], text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def inputs(
    dataset: Path, scales: list[int], names: list[str], *, split: str = "test"
) -> list[tuple[Path, Instance]]:
    spec = load_dataset_config(dataset)
    files = []
    if len(set(scales)) != len(scales) or len(set(names)) != len(names):
        raise ValueError("Duplicate scale or ID")
    for row in entries(dataset, split, scales):
        name, n = row["instance_id"], row["scale"]
        if names and name not in names:
            continue
        path = row["processed"]
        if not path.is_file():
            raise FileNotFoundError(f"Unavailable partition {split}: {path}")
        if sha256(path) != row["json_sha256"]:
            raise ValueError(f"Checksum mismatch {path}")
        inst = load_processed_instance(path)
        if (
            inst.scale != n
            or inst.num_customers != n
            or inst.instance_id != name
            or inst.source_sha256 != row["xml_sha256"]
            or asdict(inst.quantization) != spec["quantization"]
        ):
            raise ValueError(f"Stale instance {path}")
        files.append((path, inst))
    if not files or set(names) - {i.instance_id for _, i in files}:
        raise ValueError("Empty or unknown instance selection")
    return files


def execute(
    instance: Instance, entry: dict[str, Any], seed: int, budget: float
) -> tuple[dict[str, Any], list[TracePoint]]:
    solver = get_solver(entry["algorithm"])
    if hasattr(solver, "prepare"):
        solver.prepare(instance)
    events: list[TracePoint] = []
    start = perf_counter()
    sol = solver.solve(instance, budget, seed, entry["params"], events.append, start)
    sol.solve_time_sec = perf_counter() - start
    sol.variant = entry["variant"]
    record = asdict(sol)
    record["validation"] = asdict(validate_routes(instance, sol.routes, sol.objective_int))
    for snap in record["stage_snapshots"].values():
        snap["validation"] = asdict(
            validate_routes(instance, snap["routes"], snap["objective_int"])
        )
    return record, events


def run_experiment_batch(
    config_path: str | Path,
    batch_id: str | None = None,
    *,
    verify_exact: bool = False,
    exact_only: bool = False,
) -> Path:
    cfg = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    if not (verify_exact or exact_only) and (lock_path := cfg.get("aco_lock")):
        from .aco_tuning import locked

        lock = locked(Path(lock_path))
        entries_aco = [e for e in cfg["solvers"] if e["algorithm"] == "aco"]
        if (
            len(entries_aco) != 1
            or cfg["split"] != "test"
            or cfg["execution"]["stochastic_seeds"] != lock["seeds"]
            or cfg["execution"]["num_threads"] != 1
            or cfg["time_budget_sec_by_scale"] != {int(k): v for k, v in lock["budgets"].items()}
            or sha256(Path(cfg["dataset_config"])) != lock["dataset"]
        ):
            raise ValueError("Frozen benchmark requires one ACO on test")
        entries_aco[0].update(variant=lock["decision"]["selected"], params=lock["params"])
        cfg["aco_lock_sha256"] = sha256(Path(lock_path))
    if verify_exact or exact_only:
        main = [e for e in cfg["solvers"] if e["algorithm"] == "exact_dp"]
        if len(main) != 1 or (verify_exact and cfg["exact_verifier"]["algorithm"] != "exact_cpsat"):
            raise ValueError("Expected one integer route solver and a CP-SAT verifier")
        cfg["solvers"] = [*main, cfg["exact_verifier"]] if verify_exact else main
        cfg["experiment_name"] = "exact_verification" if verify_exact else "exact_dp"
    dataset = Path(cfg["dataset_config"])
    split = cfg["split"]
    if cfg["experiment_name"].startswith("tune_") and split != "tune":
        raise ValueError("Tuning requires the tune split")
    files = inputs(dataset, cfg["scales"], cfg["instances"], split=split)
    execution = cfg["execution"]
    for e in cfg["solvers"]:
        e["params"] = {**cfg.get("shared_params", {}), **e.get("params", {})}
        if e["algorithm"] == "exact_cpsat":
            e["params"].setdefault("num_search_workers", execution["num_threads"])
        kind = "stochastic" if e["algorithm"] in ("aco", "lns") else "deterministic"
        e["seeds"] = execution[kind + "_seeds"]
        if not e["seeds"]:
            raise ValueError("No seeds")
    if not cfg["solvers"]:
        raise ValueError("No solvers")
    key = batch_id or datetime.now().strftime("%Y%m%d_%H%M%S_%f_") + cfg["experiment_name"]
    if not key or key in (".", "..") or Path(key).name != key:
        raise ValueError("Invalid batch id")
    log = BatchLogger(Path(cfg["output_root"]) / key)
    cwd = Path.cwd()
    log.write_run_meta(
        dict(
            batch_id=key,
            experiment_name=cfg["experiment_name"],
            config=cfg,
            git_commit=_git("rev-parse", "HEAD"),
            git_dirty=bool(_git("status", "--porcelain")),
            python=sys.version,
            ortools=version("ortools"),
            numpy=version("numpy"),
            cpu=platform.processor() or platform.machine(),
            num_threads=execution["num_threads"],
            dataset_sha256=sha256(dataset),
            source_sha256={
                p.relative_to(Path(__file__).parents[1]).as_posix(): sha256(p)
                for p in sorted(Path(__file__).parents[1].rglob("*"))
                if p.suffix in (".py", ".cpp")
            },
            inputs=[
                dict(
                    path=(p.relative_to(cwd) if p.is_relative_to(cwd) else p).as_posix(),
                    sha256=sha256(p),
                )
                for p, _ in files
            ],
        )
    )
    for _, inst in files:
        budget = cfg["time_budget_sec_by_scale"][inst.scale]
        for entry in cfg["solvers"]:
            for idx, seed in enumerate(entry["seeds"]):
                run_id = (
                    f"{key}__n{inst.scale}__{inst.instance_id}__{entry['algorithm']}"
                    f"__{entry['variant']}__s{seed}__r{idx}"
                )
                record, events = execute(inst, entry, seed, budget)
                log.append_run(
                    dict(
                        record,
                        run_id=run_id,
                        scale=inst.scale,
                        instance_id=inst.instance_id,
                        repeat_idx=idx,
                        seed=seed,
                        budget_sec=budget,
                    )
                )
                for event in events:
                    log.append_trace(dict(asdict(event), run_id=run_id))
    return log.batch_dir
