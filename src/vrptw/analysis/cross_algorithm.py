"""Recalculate the R1G3 four-algorithm comparison from the published archives."""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean
from typing import cast

SCALES = (10, 25, 50, 100)
BUDGETS = {10: 30, 25: 60, 50: 120, 100: 300}
TEST_SEEDS = (42, 43, 44)

METHODS = (
    ("exact_ir", "精确 IR"),
    ("exact_independent", "精确独立端"),
    ("heuristic", "启发式"),
    ("lns", "LNS"),
    ("aco_mmas", "ACO-MMAS"),
    ("aco_ib", "ACO-IB"),
)


@dataclass(frozen=True)
class Run:
    instance_id: str
    scale: int
    objective_int: int
    num_vehicles: int
    status: str
    stop_reason: str
    seed: int
    budget_sec: float


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def _read_json(path: Path) -> dict:
    return cast(dict, json.loads(path.read_text(encoding="utf-8")))


def _python_version(text: str) -> str:
    version = text.split()[0].strip()
    _require(bool(version), f"empty Python version in {text!r}")
    return version


def _platform_from_python(text: str) -> str:
    if "MSC" in text:
        return "Windows"
    if "linux" in text.lower():
        return "Linux"
    if "Darwin" in text:
        return "macOS"
    return "未知平台"


def _run(record: dict, *, seed: int | None = None) -> Run:
    return Run(
        instance_id=record["instance_id"],
        scale=int(record["scale"]),
        objective_int=int(record["objective_int"]),
        num_vehicles=int(record["num_vehicles"]),
        status=record["status"],
        stop_reason=record.get("stop_reason", ""),
        seed=int(record["seed"] if seed is None else seed),
        budget_sec=float(record["budget_sec"]),
    )


def _check_validation(record: dict, label: str) -> None:
    raw_validation = record.get("validation")
    _require(isinstance(raw_validation, dict), f"{label}: missing route validation")
    validation = cast(dict, raw_validation)
    _require(validation.get("is_feasible") is True, f"{label}: route validation failed")
    _require(
        validation.get("objective_matches_reported") is True,
        f"{label}: reported objective differs from validation",
    )
    _require(not validation.get("violations"), f"{label}: validation violations present")
    _require(
        validation.get("recomputed_objective_int") == int(record["objective_int"]),
        f"{label}: recomputed objective mismatch",
    )
    _require(
        validation.get("num_vehicles") == int(record["num_vehicles"]),
        f"{label}: recomputed vehicle count mismatch",
    )
    recomputed_distance = validation.get("recomputed_distance")
    if recomputed_distance is not None:
        _require(
            abs(float(recomputed_distance) - float(record["objective_int"])) < 1e-9,
            f"{label}: recomputed distance mismatch",
        )


def _check_budget(run: Run, label: str) -> None:
    _require(
        abs(run.budget_sec - BUDGETS[run.scale]) < 1e-9,
        f"{label}: unexpected budget {run.budget_sec} at scale {run.scale}",
    )


def _check_instances(
    by_instance: dict[str, list[Run]], scale_of: dict[str, int], label: str
) -> None:
    _require(
        set(by_instance) == set(scale_of),
        f"{label}: instance set differs from the exact test archive",
    )
    for scale in SCALES:
        maps = [i for i in by_instance if scale_of[i] == scale]
        _require(len(maps) == 20, f"{label}: expected 20 maps at scale {scale}, got {len(maps)}")


def load_exact(
    root: Path,
) -> tuple[dict[str, int], dict[str, int], dict[str, dict[str, list[Run]]]]:
    folder = root / "results/published/exact/test"
    meta = _read_json(folder / "run_meta.json")
    _require(meta["config"]["split"] == "test", "exact: expected test split")
    with (folder / "runs.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    _require(len(rows) == 160, f"exact: expected 160 runs, got {len(rows)}")

    ir_rows = [
        row for row in rows if row["algorithm"] == "exact_dp" and row["variant"] == "integer_routes"
    ]
    ind_rows = [
        row for row in rows if row["algorithm"] == "exact_cpsat" and row["variant"] == "independent"
    ]
    _require(len(ir_rows) == 80 and len(ind_rows) == 80, "exact: expected 80 runs per side")
    _require(
        len({row["instance_id"] for row in ir_rows}) == 80
        and len({row["instance_id"] for row in ind_rows}) == 80,
        "exact: duplicate instance ids",
    )
    _require({row["instance_id"] for row in ir_rows} == {row["instance_id"] for row in ind_rows},
             "exact: the two sides cover different instances")
    optima = {row["instance_id"]: int(row["objective_int"]) for row in ir_rows}
    scale_of = {row["instance_id"]: int(row["scale"]) for row in ir_rows}

    for row in ir_rows:
        _require(
            row["status"] == "OPTIMAL"
            and row["stop_reason"] == "PROVEN_OPTIMAL"
            and row["optimal"] == "True"
            and int(row["objective_int"]) == int(row["best_bound_int"]),
            f"exact IR did not prove {row['instance_id']} optimal",
        )
    for row in ind_rows:
        _require(row["status"] in {"FEASIBLE", "OPTIMAL"}, "exact independent side is not feasible")
        if row["status"] == "OPTIMAL":
            _require(
                row["stop_reason"] == "PROVEN_OPTIMAL" and row["optimal"] == "True",
                f"exact independent OPTIMAL row not marked proven on {row['instance_id']}",
            )
            _require(
                row["best_bound_int"] != ""
                and int(row["best_bound_int"]) == int(row["objective_int"])
                and row["gap"] != ""
                and abs(float(row["gap"])) < 1e-9,
                f"exact independent OPTIMAL row has unclosed bound on {row['instance_id']}",
            )
        else:
            _require(
                row["optimal"] == "False",
                f"exact independent FEASIBLE row marked optimal on {row['instance_id']}",
            )
        _require(
            int(row["objective_int"]) >= optima[row["instance_id"]],
            f"exact independent route beats the IR optimum on {row['instance_id']}",
        )

    ir = {row["instance_id"]: [_run(row)] for row in ir_rows}
    independent = {row["instance_id"]: [_run(row)] for row in ind_rows}
    for label, group in (("exact_ir", ir), ("exact_independent", independent)):
        for runs in group.values():
            _require(len(runs) == 1, f"{label}: expected one run per instance")
            _require(runs[0].seed == 42, f"{label}: expected recorded seed 42")
            _check_budget(runs[0], label)
    _check_instances(ir, scale_of, "exact_ir")
    _check_instances(independent, scale_of, "exact_independent")
    return optima, scale_of, {"exact_ir": ir, "exact_independent": independent}


def load_heuristic(root: Path) -> dict[str, dict[str, list[Run]]]:
    folder = root / "results/published/heuristic/r1g3_independent_test"
    meta = _read_json(folder / "run_meta.json")
    config = meta["config"]
    solvers = config["solvers"]
    _require(len(solvers) == 1 and solvers[0]["variant"] == "insertion_plus_ls",
             "heuristic: unexpected solver variant")
    _require(solvers[0]["seeds"] == [42], "heuristic: expected single seed 42")
    _require(config["execution"]["stochastic_seeds"] == [42, 43, 44],
             "heuristic: unexpected stochastic seed list")
    _require(
        config["time_budget_sec_by_scale"] == {str(k): float(v) for k, v in BUDGETS.items()},
        "heuristic: unexpected time budgets",
    )

    records = _read_jsonl(folder / "runs.jsonl")
    _require(len(records) == 80, f"heuristic: expected 80 runs, got {len(records)}")
    group: dict[str, list[Run]] = defaultdict(list)
    for record in records:
        _require(
            record["algorithm"] == "heuristic" and record["variant"] == "insertion_plus_ls",
            "heuristic: unexpected run variant",
        )
        _require(record["status"] == "FEASIBLE", "heuristic: infeasible run in archive")
        _require(record["stop_reason"] == "LOCAL_OPTIMUM", "heuristic: run hit a non-local stop")
        _check_validation(record, f"heuristic:{record.get('instance_id', '?')}")
        run = _run(record)
        _require(run.seed == 42, "heuristic: expected seed 42")
        _check_budget(run, "heuristic")
        group[run.instance_id].append(run)
    for runs in group.values():
        _require(len(runs) == 1, "heuristic: expected one run per instance")
    return {"heuristic": dict(group)}


def load_lns(root: Path) -> dict[str, dict[str, list[Run]]]:
    folder = root / "results/published/lns/test-shared-init"
    meta = _read_json(folder / "run_meta.json")
    config = meta["config"]
    solvers = config["solvers"]
    _require(len(solvers) == 1 and solvers[0]["variant"] == "alternating",
             "LNS: unexpected solver variant")
    params = solvers[0]["params"]
    _require(
        params["destroy_mode"] == "alternating"
        and abs(float(params["remove_ratio"]) - 0.1) < 1e-12
        and params["repair_mode"] == "most_constrained_first",
        "LNS: unexpected fixed test configuration",
    )
    _require(solvers[0]["seeds"] == [42, 43, 44], "LNS: expected seeds 42, 43, 44")
    _require(
        config["time_budget_sec_by_scale"] == {str(k): float(v) for k, v in BUDGETS.items()},
        "LNS: unexpected time budgets",
    )

    records = _read_jsonl(folder / "runs.jsonl")
    _require(len(records) == 240, f"LNS: expected 240 runs, got {len(records)}")
    group: dict[str, list[Run]] = defaultdict(list)
    for record in records:
        _require(
            record["algorithm"] == "lns" and record["variant"] == "alternating",
            "LNS: unexpected run variant",
        )
        _require(record["status"] == "FEASIBLE", "LNS: infeasible run in archive")
        _require(record["stop_reason"] == "TIME_LIMIT", "LNS: run did not stop at the time limit")
        _check_validation(record, f"lns:{record.get('instance_id', '?')}")
        run = _run(record)
        _check_budget(run, "lns")
        group[run.instance_id].append(run)
    for inst, runs in group.items():
        _require(
            sorted(r.seed for r in runs) == list(TEST_SEEDS),
            f"LNS: seeds mismatch on {inst}",
        )
    return {"lns": dict(group)}


def _lock_config(lock: dict, batch_config: dict, label: str) -> None:
    expected = lock["params"] if label == "mmas" else lock["baseline"]
    entries = [
        solver
        for solver in batch_config["solvers"]
        if solver["variant"] == label
    ]
    _require(len(entries) == 1, f"ACO: missing {label} solver in batch config")
    params = entries[0]["params"]
    for key in (
        "strategy",
        "alpha",
        "beta",
        "gamma",
        "evaporation_rate",
        "num_ants",
        "initial_pheromone",
        "mmas_min_ratio",
    ):
        _require(params[key] == expected[key], f"ACO: {label} {key} differs from frozen lock")


def load_aco(root: Path) -> dict[str, dict[str, list[Run]]]:
    lock = _read_json(root / "configs/aco_lock.json")
    _require(
        lock["decision"]["selected"] == "mmas_a10_b20_g00_r01",
        "ACO: unexpected frozen choice",
    )
    _require(lock["seeds"] == list(TEST_SEEDS), "ACO: unexpected lock seeds")
    _require(
        lock["budgets"] == {str(k): v for k, v in BUDGETS.items()},
        "ACO: unexpected lock budgets",
    )

    batches = sorted((root / "results/published/aco/batches").glob("*validation*"))
    _require(len(batches) == 80, f"ACO: expected 80 validation batches, got {len(batches)}")
    groups: dict[str, dict[str, list[Run]]] = {"aco_mmas": defaultdict(list),
                                               "aco_ib": defaultdict(list)}
    seen_instances: set[str] = set()
    for folder in batches:
        meta = _read_json(folder / "run_meta.json")
        config = meta["config"]
        _require(config["split"] == "test", f"ACO: {folder.name} is not a test batch")
        _require(len(config["instances"]) == 1, f"ACO: {folder.name} has unexpected instance list")
        instance_id = config["instances"][0]
        scale = int(config["scales"][0])
        _require(
            config["time_budget_sec_by_scale"] == {str(scale): BUDGETS[scale]},
            f"ACO: {folder.name} has unexpected time budget",
        )
        _require(
            config["execution"]["stochastic_seeds"] == list(TEST_SEEDS),
            f"ACO: {folder.name} has unexpected seeds",
        )
        _lock_config(lock, config, "mmas")
        _lock_config(lock, config, "ib")

        records = _read_jsonl(folder / "runs.jsonl")
        _require(len(records) == 6, f"ACO: {folder.name} expected 6 runs, got {len(records)}")
        _require(instance_id not in seen_instances, f"ACO: duplicate batch for {instance_id}")
        seen_instances.add(instance_id)
        for record in records:
            _require(record["algorithm"] == "aco", f"ACO: {folder.name} has unexpected algorithm")
            _require(record["instance_id"] == instance_id, f"ACO: {folder.name} instance mismatch")
            _require(int(record["scale"]) == scale, f"ACO: {folder.name} scale mismatch")
            _require(record["status"] == "FEASIBLE", f"ACO: {folder.name} has infeasible run")
            _require(
                record["stop_reason"] == "TIME_LIMIT",
                f"ACO: {folder.name} has a non-time-limit stop",
            )
            _check_validation(record, f"aco:{folder.name}")
            run = _run(record)
            _check_budget(run, "aco")
            _require(run.seed in TEST_SEEDS, f"ACO: {folder.name} has unexpected seed")
            target = "aco_mmas" if record["variant"] == "mmas" else "aco_ib"
            _require(record["variant"] in {"mmas", "ib"}, f"ACO: {folder.name} variant mismatch")
            groups[target][instance_id].append(run)

    for key, group in groups.items():
        for inst, runs in group.items():
            _require(
                sorted(r.seed for r in runs) == list(TEST_SEEDS),
                f"ACO: {key} seeds mismatch on {inst}",
            )
    return {k: dict(v) for k, v in groups.items()}


def load_environment(root: Path) -> dict[str, str]:
    protocol = _read_json(root / "configs/protocol.json")
    expected_python = str(protocol["python"])
    expected_ortools = str(protocol["ortools"])
    expected_numpy = str(protocol["numpy"])

    exact = _read_json(root / "results/published/exact/test/run_meta.json")
    hardware = exact["hardware"]
    versions = exact["versions"]
    _require(exact.get("num_threads") == 1, "exact: expected single thread")
    _require(
        versions.get("ortools") == expected_ortools and versions.get("numpy") == expected_numpy,
        "exact: ortools/numpy versions differ from protocol",
    )
    exact_py = _python_version(str(versions["python"]))
    _require(exact_py == expected_python, "exact: Python version differs from protocol")
    env = {
        "exact": (
            f"{hardware['cpu']}（macOS {hardware['macos']}，{hardware['physical_cores']} 核，"
            f"{hardware['ram_gib']} GiB，Python {exact_py}）"
        )
    }
    for key, relpath in (
        ("heuristic", "results/published/heuristic/r1g3_independent_test/run_meta.json"),
        ("lns", "results/published/lns/test-shared-init/run_meta.json"),
    ):
        meta = _read_json(root / relpath)
        _require(meta.get("num_threads") == 1, f"{key}: expected single thread")
        _require(
            meta.get("ortools") == expected_ortools and meta.get("numpy") == expected_numpy,
            f"{key}: ortools/numpy versions differ from protocol",
        )
        py_text = str(meta["python"])
        py = _python_version(py_text)
        _require(py == expected_python, f"{key}: Python version differs from protocol")
        cpu = str(meta["cpu"])
        _require(bool(cpu), f"{key}: empty cpu metadata")
        env[key] = f"{cpu}（{_platform_from_python(py_text)}，Python {py}）"

    batches = sorted((root / "results/published/aco/batches").glob("*validation*"))
    _require(len(batches) == 80, f"ACO: expected 80 validation batches, got {len(batches)}")
    aco_env: set[tuple[str, str, str, str, object]] = set()
    for folder in batches:
        meta = _read_json(folder / "run_meta.json")
        aco_env.add(
            (
                str(meta["cpu"]),
                str(meta["python"]),
                str(meta.get("ortools")),
                str(meta.get("numpy")),
                meta.get("num_threads"),
            )
        )
    _require(len(aco_env) == 1, "ACO: validation batches disagree on environment")
    cpu, py_text, ortools, numpy, threads = next(iter(aco_env))
    _require(threads == 1, "ACO: expected single thread")
    _require(
        ortools == expected_ortools and numpy == expected_numpy,
        "ACO: ortools/numpy versions differ from protocol",
    )
    py = _python_version(py_text)
    _require(bool(cpu), "ACO: empty cpu metadata")
    env["aco"] = f"{cpu}（{_platform_from_python(py_text)}，Python {py}）"
    env["aco_python"] = py
    env["protocol_python"] = expected_python
    return env


def compute_metrics(
    runs: dict[str, dict[str, list[Run]]],
    optima: dict[str, int],
    scale_of: dict[str, int],
) -> dict[str, dict[int, dict[str, float | int]]]:
    metrics: dict[str, dict[int, dict[str, float | int]]] = {}
    for key, _ in METHODS:
        by_instance = runs[key]
        per_scale: dict[int, dict[str, float | int]] = {}
        for scale in SCALES:
            instances = sorted(i for i in by_instance if scale_of[i] == scale)
            _require(len(instances) == 20, f"{key}: expected 20 maps at scale {scale}")
            distances = []
            vehicles = []
            gaps = []
            feasible_runs = 0
            total_runs = 0
            feasible_maps = 0
            proven = 0
            hits = 0
            maps_with_hit = 0
            maps_mean_opt = 0
            for inst in instances:
                group = by_instance[inst]
                _require(bool(group), f"{key}: no runs for {inst}")
                _require(
                    all(r.status in {"FEASIBLE", "OPTIMAL"} for r in group),
                    f"{key}: infeasible run on {inst}",
                )
                _require(all(r.objective_int > 0 for r in group), f"{key}: non-positive objective")
                optimum = optima[inst]
                _require(optimum > 0, f"{key}: non-positive optimum on {inst}")
                _require(
                    all(r.objective_int >= optimum for r in group),
                    f"{key}: route beats IR optimum on {inst}",
                )
                mean_objective = fmean(r.objective_int for r in group)
                total_runs += len(group)
                feasible_runs += len(group)
                feasible_maps += 1
                proven += int(all(r.status == "OPTIMAL" for r in group))
                hits += sum(r.objective_int == optimum for r in group)
                maps_with_hit += int(any(r.objective_int == optimum for r in group))
                maps_mean_opt += int(abs(mean_objective - optimum) < 1e-9)
                distances.append(mean_objective)
                vehicles.append(fmean(r.num_vehicles for r in group))
                gaps.append(fmean(100.0 * (r.objective_int - optimum) / optimum for r in group))
            per_scale[scale] = {
                "maps": len(instances),
                "runs": total_runs,
                "feasible_runs": feasible_runs,
                "feasible_maps": feasible_maps,
                "proven": proven,
                "hits": hits,
                "maps_with_hit": maps_with_hit,
                "maps_mean_opt": maps_mean_opt,
                "distance": fmean(distances),
                "vehicles": fmean(vehicles),
                "gap_pct": fmean(gaps),
            }
        metrics[key] = per_scale
    return metrics


def _summary_rows(path: Path, label: str) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    _require(bool(rows), f"{label}: summary has no data rows")
    return rows


def check_archived_summaries(
    root: Path,
    metrics: dict[str, dict[int, dict[str, float | int]]],
) -> None:
    seen_heuristic: set[int] = set()
    heuristic_csv = "results/published/heuristic/r1g3_independent_test/scale_summary.csv"
    for row in _summary_rows(root / heuristic_csv, "heuristic"):
        scale = int(row["scale"])
        _require(scale in SCALES, f"heuristic: unexpected scale {scale}")
        _require(scale not in seen_heuristic, f"heuristic: duplicate scale {scale}")
        seen_heuristic.add(scale)
        expected = metrics["heuristic"][scale]
        _require(
            int(row["runs"]) == int(expected["runs"]),
            f"heuristic summary runs mismatch at scale {scale}",
        )
        _require(
            abs(float(row["mean_final_distance"]) - float(expected["distance"])) < 1e-6,
            f"heuristic summary distance mismatch at scale {scale}",
        )
        _require(
            abs(float(row["mean_final_vehicles"]) - float(expected["vehicles"])) < 1e-6,
            f"heuristic summary vehicle mismatch at scale {scale}",
        )
    _require(
        seen_heuristic == set(SCALES),
        f"heuristic summary missing scales: {sorted(set(SCALES) - seen_heuristic)}",
    )

    seen_lns: set[int] = set()
    lns_csv = "results/published/lns/test-shared-init/scales.csv"
    for row in _summary_rows(root / lns_csv, "LNS"):
        scale = int(row["scale"])
        _require(scale in SCALES, f"LNS: unexpected scale {scale}")
        _require(scale not in seen_lns, f"LNS: duplicate scale {scale}")
        seen_lns.add(scale)
        expected = metrics["lns"][scale]
        _require(
            int(row["runs"]) == int(expected["runs"]),
            f"LNS summary runs mismatch at scale {scale}",
        )
        _require(
            abs(float(row["mean_final_objective_int"]) - float(expected["distance"])) < 1e-6,
            f"LNS summary distance mismatch at scale {scale}",
        )
        _require(
            abs(float(row["mean_vehicles"]) - float(expected["vehicles"])) < 1e-6,
            f"LNS summary vehicle mismatch at scale {scale}",
        )
    _require(
        seen_lns == set(SCALES),
        f"LNS summary missing scales: {sorted(set(SCALES) - seen_lns)}",
    )

    seen_aco: set[tuple[str, int]] = set()
    aco_csv = "results/published/aco/summary/scale_summary.csv"
    for row in _summary_rows(root / aco_csv, "ACO"):
        variant = row["variant"]
        _require(variant in {"ib", "mmas"}, f"ACO: unexpected summary variant {variant}")
        scale = int(row["scale"])
        _require(scale in SCALES, f"ACO: unexpected summary scale {scale}")
        pair = (variant, scale)
        _require(pair not in seen_aco, f"ACO: duplicate summary row for {pair}")
        seen_aco.add(pair)
        key = {"ib": "aco_ib", "mmas": "aco_mmas"}[variant]
        expected = metrics[key][scale]
        _require(
            int(row["runs"]) == int(expected["runs"]),
            f"ACO summary runs mismatch for {variant} at scale {scale}",
        )
        _require(
            abs(float(row["total_distance"]) - float(expected["distance"])) < 1e-6,
            f"ACO summary distance mismatch for {variant} at scale {scale}",
        )
        _require(
            abs(float(row["num_vehicles"]) - float(expected["vehicles"])) < 1e-6,
            f"ACO summary vehicle mismatch for {variant} at scale {scale}",
        )
        _require(
            abs(float(row["gap_pct"]) - float(expected["gap_pct"])) < 1e-6,
            f"ACO summary gap mismatch for {variant} at scale {scale}",
        )
    expected_aco_pairs = {(variant, scale) for variant in ("ib", "mmas") for scale in SCALES}
    _require(
        seen_aco == expected_aco_pairs,
        f"ACO summary missing rows: {sorted(expected_aco_pairs - seen_aco)}",
    )

    _require(metrics["exact_ir"][10]["proven"] == 20, "exact IR proof count mismatch at 10")
    _require(
        sum(metrics["exact_ir"][scale]["proven"] for scale in SCALES) == 80,
        "exact IR should prove all 80 instances",
    )
    _require(
        [metrics["exact_independent"][scale]["proven"] for scale in SCALES] == [20, 20, 0, 0],
        "exact independent proof counts differ from the report",
    )


def _close(value: float, expected: float, tolerance: float = 0.005) -> bool:
    return abs(value - expected) <= tolerance


def _rounded(value: float) -> float:
    return float(f"{value:.2f}")


def _per_map_record(
    left: dict[str, list[Run]], right: dict[str, list[Run]], instances: list[str]
) -> tuple[int, int, int]:
    wins = ties = losses = 0
    for inst in instances:
        left_value = fmean(run.objective_int for run in left[inst])
        right_value = fmean(run.objective_int for run in right[inst])
        if left_value < right_value:
            wins += 1
        elif left_value == right_value:
            ties += 1
        else:
            losses += 1
    return wins, ties, losses


def check_report_claims(
    runs: dict[str, dict[str, list[Run]]],
    optima: dict[str, int],
    scale_of: dict[str, int],
    metrics: dict[str, dict[int, dict[str, float | int]]],
) -> None:
    total_runs = sum(
        sum(len(group) for group in by_instance.values()) for by_instance in runs.values()
    )
    main_runs = sum(
        sum(len(group) for group in runs[key].values())
        for key in ("exact_ir", "heuristic", "lns", "aco_mmas")
    )
    _require(total_runs == 960, f"expected 960 total runs, got {total_runs}")
    _require(main_runs == 640, f"expected 640 main-method runs, got {main_runs}")

    ir = runs["exact_ir"]
    independent = runs["exact_independent"]
    proven = sum(group[0].status == "OPTIMAL" for group in independent.values())
    same = sum(independent[i][0].objective_int == ir[i][0].objective_int for i in ir)
    same_unproven = [
        i
        for i in ir
        if independent[i][0].objective_int == ir[i][0].objective_int
        and independent[i][0].status != "OPTIMAL"
    ]
    shorter = sum(ir[i][0].objective_int < independent[i][0].objective_int for i in ir)
    longer = sum(ir[i][0].objective_int > independent[i][0].objective_int for i in ir)
    _require(
        proven == 40 and same == 42 and len(same_unproven) == 2,
        "exact proof/same-distance counts differ from the report",
    )
    _require(shorter == 38 and longer == 0, "exact pairwise counts differ from the report")
    _require(
        sorted(scale_of[i] for i in same_unproven) == [50, 50],
        "exact unproven same-distance scales differ from the report",
    )

    delta_by_scale: list[float] = []
    for scale in SCALES:
        instances = [i for i in ir if scale_of[i] == scale]
        delta_by_scale.append(
            fmean(
                100.0
                * (ir[i][0].objective_int - independent[i][0].objective_int)
                / independent[i][0].objective_int
                for i in instances
            )
        )
    for got, want in zip(delta_by_scale, (0.0, 0.0, -2.04, -6.39), strict=True):
        _require(_close(got, want), f"exact Delta mismatch: {delta_by_scale}")
    _require(
        _close(fmean(delta_by_scale), -2.11),
        f"exact overall relative difference mismatch: {delta_by_scale}",
    )

    _require(
        [_rounded(float(metrics["heuristic"][scale]["gap_pct"])) for scale in SCALES]
        == [6.79, 9.11, 13.43, 17.02],
        "heuristic gap trend differs from the report",
    )

    instances_by_scale = {
        scale: sorted(i for i in runs["lns"] if scale_of[i] == scale) for scale in SCALES
    }
    _require(
        int(metrics["lns"][50]["hits"]) == 21
        and int(metrics["lns"][50]["maps_with_hit"]) == 12
        and int(metrics["lns"][100]["hits"]) == 1
        and int(metrics["lns"][100]["maps_with_hit"]) == 1,
        "LNS hit counts differ from the report",
    )

    lns_vs_heuristic = [
        _per_map_record(runs["lns"], runs["heuristic"], instances_by_scale[scale])
        for scale in SCALES
    ]
    _require(
        lns_vs_heuristic == [(6, 9, 5), (19, 0, 1), (20, 0, 0), (20, 0, 0)],
        f"LNS-vs-heuristic counts differ from the report: {lns_vs_heuristic}",
    )

    strict_best: dict[int, int] = {}
    for scale in SCALES:
        count = 0
        for inst in instances_by_scale[scale]:
            lns_value = fmean(r.objective_int for r in runs["lns"][inst])
            others = [
                fmean(r.objective_int for r in runs[key][inst])
                for key in ("heuristic", "aco_mmas", "aco_ib")
            ]
            if all(lns_value < value for value in others):
                count += 1
        strict_best[scale] = count
    _require(
        strict_best == {10: 1, 25: 15, 50: 20, 100: 20},
        f"LNS strict-best counts differ from the report: {strict_best}",
    )

    lns_vs_independent: dict[int, int] = {}
    for scale in SCALES:
        lns_vs_independent[scale] = sum(
            fmean(r.objective_int for r in runs["lns"][inst])
            < independent[inst][0].objective_int
            for inst in instances_by_scale[scale]
        )
    _require(
        lns_vs_independent[50] == 18 and lns_vs_independent[100] == 20,
        f"LNS-vs-independent counts differ from the report: {lns_vs_independent}",
    )

    pair_counts: list[list[int]] = []
    improvements: list[float] = []
    for scale in SCALES:
        wins = ties = losses = 0
        gains: list[float] = []
        for inst in instances_by_scale[scale]:
            mmas = {r.seed: r.objective_int for r in runs["aco_mmas"][inst]}
            ib = {r.seed: r.objective_int for r in runs["aco_ib"][inst]}
            for seed in TEST_SEEDS:
                if mmas[seed] < ib[seed]:
                    wins += 1
                elif mmas[seed] == ib[seed]:
                    ties += 1
                else:
                    losses += 1
                gains.append(100.0 * (ib[seed] - mmas[seed]) / ib[seed])
        pair_counts.append([wins, ties, losses])
        improvements.append(fmean(gains))
    _require(
        pair_counts == [[24, 34, 2], [50, 5, 5], [22, 1, 37], [0, 0, 60]],
        f"ACO pairwise counts differ from the report: {pair_counts}",
    )
    for got, want in zip(improvements, (0.76, 3.23, -0.88, -17.93), strict=True):
        _require(
            _close(got, want), f"ACO paired improvement differs from the report: {improvements}"
        )

    mmas10 = metrics["aco_mmas"][10]
    _require(
        int(mmas10["hits"]) == 50
        and int(mmas10["maps_with_hit"]) == 17
        and int(mmas10["maps_mean_opt"]) == 16,
        "MMAS scale-10 hit counts differ from the report",
    )
    _require(int(metrics["aco_mmas"][25]["hits"]) == 3, "MMAS scale-25 hit count differs")
    _require(
        int(metrics["aco_mmas"][50]["hits"]) == 0 and int(metrics["aco_mmas"][100]["hits"]) == 0,
        "MMAS large-scale hit counts differ from the report",
    )


def _percent(value: float) -> str:
    if abs(value) < 1e-9:
        return "0.00"
    return f"{value:.2f}"


def _seeds(seeds: list[int]) -> str:
    return "、".join(str(seed) for seed in sorted(seeds))


def _tex_path(path: str) -> str:
    normalized = path.replace("\\", "/").rstrip("/")
    escaped = (
        normalized.replace("_", r"\_\allowbreak ")
        .replace("/", r"/\allowbreak ")
    )
    return rf"\texttt{{{escaped}}}"


def _runs_per_instance(runs: dict[str, list[Run]], label: str) -> int:
    counts = {len(group) for group in runs.values()}
    _require(len(counts) == 1, f"{label}: uneven run counts per instance")
    return counts.pop()


def render_tables(
    metrics: dict[str, dict[int, dict[str, float | int]]],
    runs: dict[str, dict[str, list[Run]]],
    env: dict[str, str],
) -> tuple[str, str]:
    lines = [
        r"\begin{table}[H]",
        r"\centering",
        r"\caption{R1G3 独立测试的四类算法分层对比（每档 20 例）}"
        r"\label{tab:common:cross}",
        r"\small",
        r"\setlength{\tabcolsep}{2pt}",
        r"\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}lrrrrrrrrrrrr@{}}",
        r"\toprule",
        r"\multirow{2}{*}{方法} & \multicolumn{3}{c}{10 客户} & \multicolumn{3}{c}{25 客户}"
        r" & \multicolumn{3}{c}{50 客户} & \multicolumn{3}{c}{100 客户}\\",
        r"\cmidrule(lr){2-4}\cmidrule(lr){5-7}\cmidrule(lr){8-10}\cmidrule(l){11-13}",
        r" & 距离 & 车数 & 偏差 & 距离 & 车数 & 偏差 & 距离 & 车数 & 偏差"
        r" & 距离 & 车数 & 偏差\\",
        r"\midrule",
    ]
    for key, label in METHODS:
        cells = [label]
        for scale in SCALES:
            item = metrics[key][scale]
            cells.extend(
                [
                    f"{float(item['distance']):.2f}",
                    f"{float(item['vehicles']):.2f}",
                    _percent(float(item["gap_pct"])),
                ]
            )
        lines.append(" & ".join(cells) + r" \\")
    lines.extend(
        [
            r"\bottomrule",
            r"\end{tabular*}",
            r"\reportnote{距离为整数总距离，车数为非空路线数。偏差按式~\eqref{eq:benchmark:gap}"
            r" 逐次计算，单位为百分数，先在同一实例的种子间平均，再在档内对 20 例等权平均。"
            r"四档中每种方法均有 20/20 图可行（全部运行可行）；精确 IR 的 80 例全部证优，"
            r"精确独立端只在 10、25 客户共 40 例证优。}",
            r"\end{table}",
            "",
        ]
    )
    metrics_table = "\n".join(lines)

    sources = {
        "exact_ir": _tex_path("results/published/exact/test/") + "（IR 侧）",
        "exact_independent": _tex_path("results/published/exact/test/")
        + "（Routing+CP-SAT 侧）",
        "heuristic": _tex_path("results/published/heuristic/r1g3_independent_test/"),
        "lns": _tex_path("results/published/lns/test-shared-init/"),
        "aco_mmas": _tex_path("results/published/aco/batches/*validation*/") + "（MMAS）",
        "aco_ib": _tex_path("results/published/aco/batches/*validation*/") + "（IB）",
    }
    lines = [
        r"\begin{table}[H]",
        r"\centering",
        r"\caption{R1G3 横向对比的数据来源、种子与单次时限}"
        r"\label{tab:common:protocol}",
        r"\small",
        r"\setlength{\tabcolsep}{3pt}",
        r"\begin{tabularx}{\linewidth}{@{}l c >{\raggedright\arraybackslash}X c c l@{}}",
        r"\toprule",
        r"方法 & 可行率（10/25/50/100，\%） & 数据来源（归档路径） & 种子 & 每例次数"
        r" & 单次时限（秒） \\",
        r"\midrule",
    ]
    for key, label in METHODS:
        rates = []
        for scale in SCALES:
            item = metrics[key][scale]
            rates.append(f"{100.0 * int(item['feasible_runs']) / int(item['runs']):.0f}")
        feasible = "/".join(rates)
        seeds = _seeds(sorted({r.seed for group in runs[key].values() for r in group}))
        count = _runs_per_instance(runs[key], key)
        budget = "/".join(str(BUDGETS[scale]) for scale in SCALES)
        lines.append(
            " & ".join(
                [label, feasible, sources[key], seeds, str(count), budget]
            )
            + r" \\"
        )
    total_runs = sum(
        sum(len(group) for group in by_instance.values()) for by_instance in runs.values()
    )
    main_runs = sum(
        sum(len(group) for group in runs[key].values())
        for key in ("exact_ir", "heuristic", "lns", "aco_mmas")
    )
    lines.extend(
        [
            r"\bottomrule",
            r"\end{tabularx}",
            r"\reportnote{单次时限按 10、25、50、100 客户依次为 30、60、120、300 秒，四份归档相同。"
            r"精确两端与启发式每例各运行一次（记录种子 42）；LNS 与 ACO 每个配置每例运行 3 次"
            rf"（种子 42、43、44）。六行合计 {total_runs} 次运行，其中主方法 "
            rf"IR、启发式、LNS、ACO-MMAS 合计 {main_runs} 次；全部返回可行解。"
            r"ACO 验证每档 120 次运行（20 例 $\times$ 2 配置 $\times$ 3 种子），"
            r"每档名义累计预算为 1、2、4、10 小时（120 次 $\times$ 单次上限）；"
            r"第~\ref{sec:aco:validation} 节所列档级小时数即此合计，不是单次时限。"
            r"停止条件：IR 证优后停止，独立端证优或时限停止，启发式在局部最优停止，"
            r"LNS 与 ACO 验证全部达到时限。运行环境据各归档 \texttt{run\_meta.json}："
            + env["exact"]
            + "；启发式 "
            + env["heuristic"]
            + "；LNS "
            + env["lns"]
            + "；ACO "
            + (
                env["aco"]
                if env["aco_python"] == env["protocol_python"]
                else env["aco"][:-1]
                + f"；偏离 \\texttt{{configs/protocol.json}} 的 {env['protocol_python']} 目标）"
            )
            + "；均单线程。}",
            r"\end{table}",
            "",
        ]
    )
    return metrics_table, "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."), help="repository root")
    parser.add_argument(
        "--tables-dir",
        type=Path,
        default=None,
        help="output directory (default: <root>/report/src/tables/common)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify the generated fragments match the files on disk without writing",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    tables_dir = args.tables_dir or root / "report/src/tables/common"

    optima, scale_of, exact_runs = load_exact(root)
    heuristic_runs = load_heuristic(root)
    lns_runs = load_lns(root)
    aco_runs = load_aco(root)
    env = load_environment(root)
    runs = {**exact_runs, **heuristic_runs, **lns_runs, **aco_runs}
    for key, _ in METHODS:
        _check_instances(runs[key], scale_of, key)
    metrics = compute_metrics(runs, optima, scale_of)
    check_archived_summaries(root, metrics)
    check_report_claims(runs, optima, scale_of, metrics)

    metrics_table, protocol_table = render_tables(metrics, runs, env)
    outputs = {
        "r1g3_cross_algorithm.tex": metrics_table,
        "r1g3_cross_protocol.tex": protocol_table,
    }
    if args.check:
        for name, text in outputs.items():
            target = tables_dir / name
            _require(
                target.exists() and target.read_text(encoding="utf-8") == text,
                f"{target} is missing or stale; rerun without --check",
            )
        print("Cross-algorithm table fragments match the published archives")
        return 0

    tables_dir.mkdir(parents=True, exist_ok=True)
    for name, text in outputs.items():
        (tables_dir / name).write_text(text, encoding="utf-8")
    print(f"Wrote {', '.join(outputs)} to {tables_dir}")
    for key, label in METHODS:
        summary = " ".join(
            f"{scale}:{float(metrics[key][scale]['distance']):.2f}"
            f"/{float(metrics[key][scale]['vehicles']):.2f}"
            f"/{float(metrics[key][scale]['gap_pct']):.2f}%"
            for scale in SCALES
        )
        print(f"{label}: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
