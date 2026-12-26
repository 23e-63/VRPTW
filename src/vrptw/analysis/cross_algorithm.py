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
            and row["optimal"] == "True"
            and int(row["objective_int"]) == int(row["best_bound_int"]),
            f"exact IR did not prove {row['instance_id']} optimal",
        )
    for row in ind_rows:
        _require(row["status"] in {"FEASIBLE", "OPTIMAL"}, "exact independent side is not feasible")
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


def load_heuristic(root: Path) -> tuple[dict[str, dict[str, list[Run]]], dict]:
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
        run = _run(record)
        _require(run.seed == 42, "heuristic: expected seed 42")
        _check_budget(run, "heuristic")
        group[run.instance_id].append(run)
    for runs in group.values():
        _require(len(runs) == 1, "heuristic: expected one run per instance")
    return {"heuristic": dict(group)}, {
        "ops": list(solvers[0]["params"]["local_search_ops"]),
    }


def load_lns(root: Path) -> tuple[dict[str, dict[str, list[Run]]], dict]:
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
        run = _run(record)
        _check_budget(run, "lns")
        group[run.instance_id].append(run)
    for inst, runs in group.items():
        _require(
            sorted(r.seed for r in runs) == list(TEST_SEEDS),
            f"LNS: seeds mismatch on {inst}",
        )
    return {"lns": dict(group)}, {"remove_ratio": float(params["remove_ratio"])}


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


def load_aco(root: Path) -> tuple[dict[str, dict[str, list[Run]]], dict]:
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
    return {k: dict(v) for k, v in groups.items()}, {
        "mmas": lock["params"],
        "ib": lock["baseline"],
    }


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
            for inst in instances:
                group = by_instance[inst]
                _require(bool(group), f"{key}: no runs for {inst}")
                total_runs += len(group)
                feasible_runs += sum(r.status in {"FEASIBLE", "OPTIMAL"} for r in group)
                feasible_maps += int(all(r.status in {"FEASIBLE", "OPTIMAL"} for r in group))
                proven += int(all(r.status == "OPTIMAL" for r in group))
                optimum = optima[inst]
                distances.append(fmean(r.objective_int for r in group))
                vehicles.append(fmean(r.num_vehicles for r in group))
                gaps.append(fmean(100.0 * (r.objective_int - optimum) / optimum for r in group))
            per_scale[scale] = {
                "maps": len(instances),
                "runs": total_runs,
                "feasible_runs": feasible_runs,
                "feasible_maps": feasible_maps,
                "proven": proven,
                "distance": fmean(distances),
                "vehicles": fmean(vehicles),
                "gap_pct": fmean(gaps),
            }
        metrics[key] = per_scale
    return metrics


def check_archived_summaries(
    root: Path,
    metrics: dict[str, dict[int, dict[str, float | int]]],
) -> None:
    checks = (
        (
            "heuristic",
            "results/published/heuristic/r1g3_independent_test/scale_summary.csv",
            {"heuristic": ("mean_final_distance", "mean_final_vehicles")},
        ),
        (
            "lns",
            "results/published/lns/test-shared-init/scales.csv",
            {"lns": ("mean_final_objective_int", "mean_vehicles")},
        ),
    )
    for label, relpath, mapping in checks:
        with (root / relpath).open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                scale = int(row["scale"])
                distance_col, vehicle_col = next(iter(mapping.values()))
                expected = metrics[label][scale]
                _require(
                    abs(float(row[distance_col]) - float(expected["distance"])) < 1e-6,
                    f"{label} summary distance mismatch at scale {scale}",
                )
                _require(
                    abs(float(row[vehicle_col]) - float(expected["vehicles"])) < 1e-6,
                    f"{label} summary vehicle mismatch at scale {scale}",
                )

    with (root / "results/published/aco/summary/scale_summary.csv").open(
        encoding="utf-8", newline=""
    ) as stream:
        for row in csv.DictReader(stream):
            key = {"ib": "aco_ib", "mmas": "aco_mmas"}[row["variant"]]
            scale = int(row["scale"])
            expected = metrics[key][scale]
            _require(
                abs(float(row["total_distance"]) - float(expected["distance"])) < 1e-6,
                f"ACO summary distance mismatch for {row['variant']} at scale {scale}",
            )
            _require(
                abs(float(row["num_vehicles"]) - float(expected["vehicles"])) < 1e-6,
                f"ACO summary vehicle mismatch for {row['variant']} at scale {scale}",
            )
            _require(
                abs(float(row["gap_pct"]) - float(expected["gap_pct"])) < 1e-6,
                f"ACO summary gap mismatch for {row['variant']} at scale {scale}",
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
        r"方法 & 可行率（10/25/50/100，\%） & 数据来源（数据端） & 种子 & 每例次数"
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
    lines.extend(
        [
            r"\bottomrule",
            r"\end{tabularx}",
            r"\reportnote{单次时限按 10、25、50、100 客户依次为 30、60、120、300 秒。"
            r"精确两端与启发式每例各运行一次（记录种子 42）；LNS 与 ACO 每个配置每例运行 3 次"
            r"（种子 42、43、44）。ACO 验证每档 120 次运行"
            r"（20 例 $\times$ 2 配置 $\times$ 3 种子），"
            r"每档合计墙钟 1、2、4、10 小时；第~\ref{sec:aco:validation} 节所列档级小时数即此合计，"
            r"不是单次时限。"
            r"停止条件：IR 证优后停止，独立端证优或时限停止，启发式在局部最优停止，"
            r"LNS 与 ACO 验证全部达到时限。}",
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
    heuristic_runs, _ = load_heuristic(root)
    lns_runs, _ = load_lns(root)
    aco_runs, _ = load_aco(root)
    runs = {**exact_runs, **heuristic_runs, **lns_runs, **aco_runs}
    for key, _ in METHODS:
        _check_instances(runs[key], scale_of, key)
    metrics = compute_metrics(runs, optima, scale_of)
    check_archived_summaries(root, metrics)

    metrics_table, protocol_table = render_tables(metrics, runs)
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
