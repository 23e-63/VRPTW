"""Tune the deterministic heuristic on the frozen R1G3 tuning partition."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import random
import re
import subprocess
import sys
from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import mean, median
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
import yaml

from vrptw.core.data_loader import load_dataset_config, load_processed_instance, sha256
from vrptw.core.schema import Instance
from vrptw.core.validator import validate_routes
from vrptw.experiment.audit import validate_batch_dir
from vrptw.experiment.logger import BatchLogger
from vrptw.experiment.runner import _git, execute, inputs, run_experiment_batch

SOURCE_ROOT = Path(__file__).resolve().parents[1]
SOLVER_SOURCES = (
    "core/schema.py",
    "core/distance.py",
    "core/validator.py",
    "solvers/heuristic/greedy_ls.py",
    "solvers/heuristic/local_search.py",
    "solvers/initial_solution.py",
    "solvers/route_metrics.py",
)


def solver_fingerprints(sources: dict[str, bytes] | None = None) -> dict[str, str]:
    if sources is None:
        sources = {name: (SOURCE_ROOT / name).read_bytes() for name in SOLVER_SOURCES}
    return {
        name: hashlib.sha256(source.replace(b"\r\n", b"\n")).hexdigest()
        for name, source in sources.items()
    }


def official_solver_fingerprints(meta: dict[str, Any]) -> dict[str, str]:
    logged = {name.replace("\\", "/"): digest for name, digest in meta["source_sha256"].items()}

    def matches(sources: dict[str, bytes]) -> bool:
        return all(
            hashlib.sha256(source).hexdigest() == logged.get(name)
            for name, source in sources.items()
        )

    sources = {name: (SOURCE_ROOT / name).read_bytes() for name in SOLVER_SOURCES}
    if matches(sources):
        return solver_fingerprints(sources)

    commit = meta.get("git_commit")
    if isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}", commit):
        try:
            sources = {
                name: subprocess.check_output(
                    ["git", "show", f"{commit}:src/vrptw/{name}"],
                    cwd=SOURCE_ROOT.parents[1],
                    stderr=subprocess.DEVNULL,
                )
                for name in SOLVER_SOURCES
            }
        except (OSError, subprocess.CalledProcessError) as error:
            raise ValueError(f"Cannot verify archived heuristic source at {commit}") from error
        if matches(sources):
            return solver_fingerprints(sources)
    raise ValueError("Neither current nor archived heuristic source matches the batch")


@dataclass(frozen=True)
class Case:
    instance: Instance
    path: Path
    sha256: str


@dataclass
class Evaluation:
    config_id: str
    params: dict[str, Any]
    rows: list[dict[str, Any]]

    @property
    def feasible_count(self) -> int:
        return sum(row["valid"] for row in self.rows)


def load_cases(dataset: Path, split: str, seed: int | None) -> list[Case]:
    index = load_dataset_config(dataset)
    if index.get("version") != "R1G3":
        raise ValueError("Expected the frozen R1G3 dataset and its integer distance policy")
    expected = {25: 50} if split == "tune" else dict.fromkeys((10, 25, 50, 100), 20)
    partitions = [part for part in index["partitions"] if part["split"] == split]
    if (
        len(partitions) != len(expected)
        or {part["scale"]: part["count"] for part in partitions} != expected
    ):
        raise ValueError(f"Unexpected R1G3 {split} partitions")
    cases = [
        Case(instance, path, sha256(path))
        for path, instance in inputs(dataset, list(expected), [], split=split)
    ]
    if seed is not None:
        cases.sort(key=lambda case: (case.instance.scale, case.instance.instance_id))
        random.Random(seed).shuffle(cases)
    return cases


def csv_row(
    record: dict[str, Any],
    case: Case,
    order: int,
    split: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    logged_check = record["validation"]
    check = asdict(validate_routes(case.instance, record["routes"], record["objective_int"]))
    if any(
        check[field] is not logged_check.get(field)
        for field in ("is_feasible", "objective_matches_reported")
    ):
        raise ValueError(f"Recorded route validation disagrees with replay: {record['run_id']}")
    initial = record["stage_snapshots"].get("initial", {})
    return dict(
        run_id=record["run_id"],
        split=split,
        scale=record["scale"],
        instance_id=record["instance_id"],
        order=order,
        input_sha256=case.sha256,
        config_id=record["variant"],
        params=json.dumps(params, sort_keys=True),
        seed=record["seed"],
        budget_sec=record["budget_sec"],
        status=record["status"],
        stop_reason=record["stop_reason"],
        valid=check["is_feasible"] and check["objective_matches_reported"] is True,
        violations=json.dumps(check["violations"]),
        objective_int=record["objective_int"],
        recomputed_objective_int=check["recomputed_objective_int"] if record["routes"] else None,
        num_vehicles=record["num_vehicles"],
        time_sec=record["solve_time_sec"],
        iterations=record["iterations"],
        initial_objective_int=initial.get("objective_int"),
        initial_time_sec=initial.get("elapsed_sec"),
        initial_routes=json.dumps(initial.get("routes")),
        routes=json.dumps(record["routes"]),
    )


def evaluate(
    config_id: str,
    params: dict[str, Any],
    cases: list[Case],
    split: str,
    config: dict[str, Any],
    log: BatchLogger,
) -> Evaluation:
    rows = []
    for order, case in enumerate(cases, 1):
        instance = case.instance
        budgets = config["budget_sec_by_scale"]
        budget = (
            budgets[instance.scale] if instance.scale in budgets else budgets[str(instance.scale)]
        )
        seed = config["seed"]
        record, events = execute(
            instance,
            dict(algorithm="heuristic", variant=config_id, params=params),
            seed,
            budget,
        )
        run_id = (
            f"{log.batch_dir.name}__n{instance.scale}__{instance.instance_id}__{config_id}__s{seed}"
        )
        record.update(
            run_id=run_id,
            scale=instance.scale,
            instance_id=instance.instance_id,
            seed=seed,
            repeat_idx=0,
            budget_sec=budget,
        )
        log.append_run(record)
        for event in events:
            log.append_trace(dict(asdict(event), run_id=run_id))
        rows.append(csv_row(record, case, order, split, params))
    return Evaluation(config_id, params, rows)


def log_metadata(
    log: BatchLogger,
    dataset: Path,
    split: str,
    config: dict[str, Any],
    cases: list[Case],
    evaluations: list[Evaluation],
) -> None:
    log.write_run_meta(
        dict(
            batch_id=log.batch_dir.name,
            experiment_name=f"heuristic_{split}",
            config=dict(
                split=split,
                dataset_config=str(dataset),
                study=config,
                solvers=[
                    dict(
                        algorithm="heuristic",
                        variant=item.config_id,
                        params=item.params,
                        seeds=[config["seed"]],
                    )
                    for item in evaluations
                ],
            ),
            git_commit=_git("rev-parse", "HEAD"),
            git_dirty=bool(_git("status", "--porcelain")),
            python=sys.version,
            numpy=np.__version__,
            cpu=platform.processor() or platform.machine(),
            num_threads=1,
            dataset_sha256=sha256(dataset),
            source_sha256={name: sha256(SOURCE_ROOT / name) for name in SOLVER_SOURCES},
            inputs=[
                dict(
                    path=(
                        case.path.relative_to(Path.cwd())
                        if case.path.is_relative_to(Path.cwd())
                        else case.path
                    ).as_posix(),
                    sha256=case.sha256,
                )
                for case in cases
            ],
        )
    )


def outcomes(evaluation: Evaluation) -> list[float]:
    return [row["objective_int"] if row["valid"] else np.inf for row in evaluation.rows]


def points(evaluations: list[Evaluation]) -> np.ndarray:
    """Two points for a win and one for a tie, summed against all other configurations."""
    values = np.asarray([outcomes(evaluation) for evaluation in evaluations])
    beats = values[:, None, :] < values[None, :, :]
    ties = values[:, None, :] == values[None, :, :]
    return np.asarray(np.sum(2 * beats + ties, axis=1) - 1, dtype=np.int64)


def comparison(left: Evaluation, right: Evaluation) -> dict[str, Any]:
    pairs = list(zip(outcomes(left), outcomes(right), strict=True))
    wins = sum(a < b for a, b in pairs)
    losses = sum(a > b for a, b in pairs)
    ties = len(pairs) - wins - losses
    diffs = [a - b for a, b in pairs if a != np.inf and b != np.inf]
    return dict(
        left_wins=wins,
        ties=ties,
        right_wins=losses,
        left_win_score=(wins + 0.5 * ties) / len(pairs),
        common_feasible=len(diffs),
        mean_left_minus_right=mean(diffs) if diffs else None,
    )


def distinct_profiles(
    evaluations: list[Evaluation],
    minimum_feasible: int,
) -> tuple[list[Evaluation], dict[str, str]]:
    """Give each distinct per-map outcome vector one place in the ranking."""
    distinct: dict[tuple[float, ...], Evaluation] = {}
    representative = {}
    for item in evaluations:
        if item.feasible_count >= minimum_feasible:
            first = distinct.setdefault(tuple(outcomes(item)), item)
            representative[item.config_id] = first.config_id
    return list(distinct.values()), representative


def search_interval(
    values: list[int],
    limit: int,
    measure: Callable[[int, str, int], Evaluation],
    log: Callable[..., None],
) -> None:
    """Probe at thirds, also test the midpoint of the tentatively dropped side."""
    if not values or limit <= 0:
        raise ValueError("Numeric search requires a nonempty grid and a positive evaluation limit")
    low, high = 0, len(values) - 1
    observed: dict[int, Evaluation] = {}

    def probe(index: int, role: str, step: int) -> Evaluation:
        if index not in observed:
            observed[index] = measure(values[index], role, step)
        return observed[index]

    step = 1
    while high - low >= 3:
        left, right = low + (high - low) // 3, high - (high - low) // 3
        left_extra, right_extra = (low + left) // 2, (right + high + 1) // 2
        new = set((left, right)) - observed.keys()
        extra_cost = max(int(i not in observed and i not in new) for i in (left_extra, right_extra))
        if len(observed) + len(new) + extra_cost > limit:
            break
        first, second = probe(left, "left_probe", step), probe(right, "right_probe", step)
        side_comparison = comparison(first, second)
        keep_left = (first.feasible_count, side_comparison["left_wins"]) >= (
            second.feasible_count,
            side_comparison["right_wins"],
        )
        extra = right_extra if keep_left else left_extra
        supplemental = probe(extra, "discarded_midpoint", step)
        preferred = first if keep_left else second
        check = comparison(supplemental, preferred)
        reopened = (supplemental.feasible_count, check["left_wins"]) > (
            preferred.feasible_count,
            check["right_wins"],
        )
        keep_low, keep_high = (low, right) if keep_left != reopened else (left, high)
        log(
            step=step,
            action="shrink",
            low=values[low],
            high=values[high],
            left=values[left],
            right=values[right],
            extra=values[extra],
            left_id=first.config_id,
            right_id=second.config_id,
            extra_id=supplemental.config_id,
            proposed_side="left" if keep_left else "right",
            reopened=reopened,
            next_low=values[keep_low],
            next_high=values[keep_high],
            **side_comparison,
            **{f"extra_{key}": value for key, value in check.items()},
        )
        low, high = keep_low, keep_high
        step += 1
    remaining = [i for i in range(low, high + 1) if i not in observed]
    slots = limit - len(observed)
    if slots < len(remaining):
        if slots == 1:
            remaining = [remaining[len(remaining) // 2]]
        elif slots > 1:
            remaining = [remaining[j * (len(remaining) - 1) // (slots - 1)] for j in range(slots)]
        else:
            remaining = []
    for index in remaining:
        probe(index, "final_grid", step)
    log(
        step=step,
        action="stop",
        low=values[low],
        high=values[high],
        reason="range_exhausted" if all(i in observed for i in range(low, high + 1)) else "budget",
        numeric_values_evaluated=len(observed),
    )


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def summaries(evaluations: list[Evaluation]) -> list[dict[str, Any]]:
    baseline = evaluations[0]
    results = []
    for item in evaluations:
        valid = [row for row in item.rows if row["valid"]]
        results.append(
            dict(
                config_id=item.config_id,
                params=json.dumps(item.params, sort_keys=True),
                runs=len(item.rows),
                feasible=item.feasible_count,
                feasible_rate=item.feasible_count / len(item.rows),
                timeouts=sum(row["stop_reason"] == "TIME_LIMIT" for row in item.rows),
                mean_objective_int=mean(r["objective_int"] for r in valid) if valid else None,
                mean_vehicles=mean(r["num_vehicles"] for r in valid) if valid else None,
                median_time_ms=1000 * median(r["time_sec"] for r in item.rows),
                **comparison(item, baseline),
            )
        )
    return results


def select(
    evaluations: list[Evaluation],
    config: dict[str, Any],
    output: Path,
) -> tuple[Evaluation, Evaluation, float]:
    default = evaluations[0]
    registered = "bootstrap_seed" in config
    if registered:
        eligible = evaluations
        representative = {item.config_id: item.config_id for item in eligible}
    else:
        eligible, representative = distinct_profiles(evaluations, default.feasible_count)
    profile_index = {item.config_id: index for index, item in enumerate(eligible)}
    map_points = points(eligible)
    totals = map_points.sum(axis=1)
    nominal_index = int(np.argmax(totals))
    nominal = eligible[nominal_index]
    maps = len(default.rows)
    repetitions = config["bootstrap_replicates"]
    rng = np.random.default_rng(config.get("bootstrap_seed", config["seed"]))
    if registered:
        samples = rng.integers(maps, size=(repetitions, maps))
        draws = np.stack([np.bincount(sample, minlength=maps) for sample in samples])
    else:
        draws = rng.multinomial(maps, np.full(maps, 1 / maps), size=repetitions)
    scores = draws @ map_points.T
    winners = np.argmax(scores, axis=1)
    if registered:
        tied = (scores == scores.max(axis=1, keepdims=True)).sum(axis=1) > 1
        winners[tied] = -1
    frequencies = np.bincount(winners[winners >= 0], minlength=len(eligible)) / len(winners)
    frequency = float(frequencies[nominal_index])
    unique_leader = np.count_nonzero(totals == totals[nominal_index]) == 1
    stable = (
        frequency >= config["minimum_selection_frequency"]
        and nominal.feasible_count >= default.feasible_count
    )
    selected = nominal if stable and (unique_leader or not registered) else default
    ranks = []
    for item in evaluations:
        represented_by = representative.get(item.config_id)
        index = profile_index[represented_by] if represented_by is not None else None
        ranks.append(
            dict(
                config_id=item.config_id,
                feasible=item.feasible_count,
                eligible=item.feasible_count >= default.feasible_count,
                profile_representative=represented_by,
                points=int(totals[index]) if index is not None else None,
                profile_bootstrap_frequency=float(frequencies[index])
                if index is not None
                else None,
                nominal_winner=item is nominal,
                selected=item is selected,
            )
        )
    write_csv(output / "selection.csv", ranks)
    write_csv(
        output / "selection_map_points.csv",
        [
            dict(
                config_id=item.config_id,
                instance_id=row["instance_id"],
                points=int(map_points[i, j]),
            )
            for i, item in enumerate(eligible)
            for j, row in enumerate(item.rows)
        ],
    )
    write_csv(
        output / "bootstrap_draws.csv",
        [
            dict(
                replicate=i,
                winner=eligible[int(winner)].config_id if winner >= 0 else None,
                resample_multiplicities=json.dumps(draw.tolist()),
            )
            for i, (winner, draw) in enumerate(zip(winners, draws, strict=True), 1)
        ],
    )
    return selected, nominal, frequency


def tune(dataset: Path, config: dict[str, Any], output: Path) -> dict[str, Any]:
    if type(config["bootstrap_replicates"]) is not int or config["bootstrap_replicates"] < 1:
        raise ValueError("bootstrap_replicates must be a positive integer")
    if not 0 <= config["minimum_selection_frequency"] <= 1:
        raise ValueError("minimum_selection_frequency must be between 0 and 1")
    cases = load_cases(dataset, "tune", config["seed"])
    log = BatchLogger(output)
    cache: dict[str, Evaluation] = {}
    requests = []
    steps: list[dict[str, Any]] = []
    coordinate_scores = []

    def measure(params: dict[str, Any], parameter: str, role: str, step: int) -> Evaluation:
        key = json.dumps(params, sort_keys=True)
        reused = key in cache
        if not reused:
            config_id = f"cfg-{len(cache) + 1:03}"
            cache[key] = evaluate(config_id, params, cases, "tune", config, log)
            print(f"{config_id}: {parameter} / {role}, 50 maps", flush=True)
        item = cache[key]
        requests.append(
            dict(
                parameter=parameter,
                role=role,
                step=step,
                config_id=item.config_id,
                value=json.dumps(params.get(parameter)),
                reused=reused,
            )
        )
        return item

    current = default = measure(config["baseline"], "baseline", "baseline", 0)

    def tune_coordinate(specification: dict[str, Any], incumbent: Evaluation) -> Evaluation:
        name = specification["name"]
        cohort = {incumbent.config_id: incumbent}

        def compare_value(value: Any, role: str, step: int) -> Evaluation:
            item = measure({**incumbent.params, name: value}, name, role, step)
            cohort[item.config_id] = item
            return item

        if "values" in specification:
            for value in specification["values"]:
                compare_value(value, "enumerate", 0)
        else:
            grid = specification["range"]
            if grid["step"] <= 0 or grid["min"] > grid["max"]:
                raise ValueError(f"Invalid numeric grid: {name}")
            values = list(range(grid["min"], grid["max"] + 1, grid["step"]))
            search_interval(
                values,
                specification["max_new_values"],
                compare_value,
                lambda **row: steps.append(dict(parameter=name, **row)),
            )
        eligible, representative = distinct_profiles(list(cohort.values()), default.feasible_count)
        totals = points(eligible).sum(axis=1)
        choice = eligible[int(np.argmax(totals))]
        scores = {item.config_id: int(score) for item, score in zip(eligible, totals, strict=True)}
        for item in cohort.values():
            profile = representative.get(item.config_id)
            coordinate_scores.append(
                dict(
                    parameter=name,
                    incumbent_id=incumbent.config_id,
                    config_id=item.config_id,
                    value=json.dumps(item.params[name]),
                    feasible=item.feasible_count,
                    eligible=profile is not None,
                    profile_representative=profile,
                    points=scores[profile] if profile is not None else None,
                    selected=item is choice,
                )
            )
        steps.append(
            dict(
                parameter=name,
                action="coordinate_choice",
                incumbent_id=incumbent.config_id,
                selected_id=choice.config_id,
                selected_value=json.dumps(choice.params[name]),
                **comparison(choice, incumbent),
            )
        )
        return choice

    for specification in config["parameters"]:
        current = tune_coordinate(specification, current)

    evaluations = list(cache.values())
    log_metadata(log, dataset, "tune", config, cases, evaluations)
    write_csv(output / "runs.csv", [row for item in evaluations for row in item.rows])
    write_csv(output / "candidate_summary.csv", summaries(evaluations))
    write_csv(output / "evaluations.csv", requests)
    write_csv(output / "search_steps.csv", steps)
    write_csv(output / "coordinate_scores.csv", coordinate_scores)
    selected, nominal, frequency = select(evaluations, config, output)
    record = dict(
        study="exploratory",
        dataset_version="R1G3",
        dataset_sha256=sha256(dataset),
        experiment_config=config,
        python=sys.version,
        numpy=np.__version__,
        machine=platform.platform(),
        source_sha256={
            name: sha256(Path(__file__).resolve().parents[1] / name)
            for name in (
                "experiment/heuristic_tuning.py",
                "analysis/heuristic_tuning_plots.py",
                "solvers/heuristic/greedy_ls.py",
                "solvers/heuristic/local_search.py",
                "solvers/initial_solution.py",
                "solvers/route_metrics.py",
                "core/validator.py",
            )
        },
        unique_configurations=len(evaluations),
        tuning_runs=sum(len(item.rows) for item in evaluations),
        baseline_config_id=default.config_id,
        baseline=default.params,
        selected_config_id=selected.config_id,
        selected=selected.params,
        nominal_config_id=nominal.config_id,
        nominal_bootstrap_frequency=frequency,
    )
    (output / "selected.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


def validate_lock(dataset: Path, selection: dict[str, Any]) -> None:
    if selection.get("study") != "official":
        raise ValueError("Independent testing requires a locked official tuning selection")
    if sha256(dataset) != selection["dataset_sha256"]:
        raise ValueError("Selection was frozen against a different dataset index")
    if selection["solver_sha256"] != solver_fingerprints():
        raise ValueError("Current heuristic source differs from the locked official source")


def run_locked_test(dataset: Path, selection: dict[str, Any], output: Path) -> None:
    validate_lock(dataset, selection)
    config = yaml.safe_load(Path("configs/main_benchmark.yaml").read_text(encoding="utf-8"))
    entries = [s for s in config["solvers"] if s["algorithm"] == "heuristic"]
    execution = selection["test_execution"]
    budgets = {int(scale): value for scale, value in execution["budget_sec_by_scale"].items()}
    if (
        config["split"] != "test"
        or sorted(config["scales"]) != [10, 25, 50, 100]
        or config["instances"]
        or config["execution"]["num_threads"] != 1
        or config["execution"]["deterministic_seeds"] != [execution["seed"]]
        or config["time_budget_sec_by_scale"] != budgets
        or len(entries) != 1
        or {**config.get("shared_params", {}), **entries[0]["params"]} != selection["selected"]
    ):
        raise ValueError("Main benchmark differs from the locked heuristic configuration")
    load_cases(dataset, "test", seed=None)
    config.update(
        experiment_name="heuristic_r1g3_test",
        dataset_config=dataset.as_posix(),
        output_root=output.parent.as_posix(),
        solvers=entries,
    )
    with TemporaryDirectory() as directory:
        path = Path(directory) / "benchmark.yaml"
        path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
        run_experiment_batch(path, output.name)


def evaluate_holdout(dataset: Path, selection: dict[str, Any], output: Path) -> None:
    validate_lock(dataset, selection)
    config = selection["test_execution"]
    cases = load_cases(dataset, "test", config["seed"])
    log = BatchLogger(output)
    default = evaluate("default", selection["baseline"], cases, "test", config, log)
    evaluated = [default]
    if selection["selected"] == selection["baseline"]:
        chosen = Evaluation(
            "selected",
            default.params,
            [dict(row, config_id="selected", reused=True) for row in default.rows],
        )
    else:
        chosen = evaluate("selected", selection["selected"], cases, "test", config, log)
        evaluated.append(chosen)
    log_metadata(log, dataset, "test", config, cases, evaluated)
    write_csv(output / "runs.csv", default.rows + chosen.rows)
    write_csv(
        output / "summary.csv",
        [
            dict(scale=scale, **row)
            for scale in sorted({case.instance.scale for case in cases})
            for row in summaries(
                [
                    Evaluation(
                        item.config_id, item.params, [r for r in item.rows if r["scale"] == scale]
                    )
                    for item in (default, chosen)
                ]
            )
        ],
    )
    from vrptw.analysis.heuristic_tuning_plots import plot_pairs

    plot_pairs(output, default.rows, chosen.rows, "R1G3 independent test")


def validate_official_inputs(meta: dict[str, Any], cases: list[Case]) -> None:
    by_instance = {(case.instance.instance_id, case.instance.scale): case.sha256 for case in cases}
    seen = set()
    for entry in meta["inputs"]:
        path = Path(entry["path"])
        if not path.is_file():
            raise ValueError(f"Missing official tuning input: {path}")
        digest = sha256(path)
        if digest != entry["sha256"]:
            raise ValueError(f"Official tuning input checksum mismatch: {path}")
        instance = load_processed_instance(path)
        key = (instance.instance_id, instance.scale)
        if key in seen or digest != by_instance.get(key):
            raise ValueError(f"Duplicate or unregistered frozen tuning input: {key}")
        seen.add(key)
    if seen != by_instance.keys():
        raise ValueError("Incomplete frozen tuning inputs")


def validate_official_traces(batch: Path, records: dict[tuple[str, str], dict[str, Any]]) -> None:
    traces: dict[str, list[dict[str, Any]]] = defaultdict(list)
    with (batch / "traces.jsonl").open(encoding="utf-8") as source:
        for line in source:
            point = json.loads(line)
            traces[point["run_id"]].append(point)

    def solution(item: dict[str, Any]) -> tuple[list[list[int]], int, float, int]:
        return item["routes"], item["objective_int"], item["total_distance"], item["num_vehicles"]

    initials: dict[str, tuple[list[list[int]], int, float, int]] = {}
    for (_, name), run in records.items():
        run_id = run["run_id"]
        points = traces.get(run_id, [])
        if run["routes"] is None:
            if points:
                raise ValueError(f"Unexpected traces for an unsolved run: {run_id}")
            continue
        initial = run["stage_snapshots"]["initial"]
        if (
            not points
            or len(points) != run["iterations"] + 1
            or points[0]["event"] != "first_feasible"
            or any(
                point["iteration"] != index or (index > 0 and point["event"] != "improvement")
                for index, point in enumerate(points)
            )
            or solution(points[0]) != solution(initial)
            or solution(points[-1]) != solution(run)
        ):
            raise ValueError(f"Incomplete or inconsistent official tuning trace: {run_id}")
        initial_solution = solution(initial)
        if initials.setdefault(name, initial_solution) != initial_solution:
            raise ValueError(f"Insertion snapshots differ between official variants: {name}")


def summarize_official(batch: Path, dataset: Path, output: Path) -> None:
    meta = json.loads((batch / "run_meta.json").read_text(encoding="utf-8"))
    cfg = meta["config"]
    expected = yaml.safe_load(Path("configs/tuning/heuristic.yaml").read_text(encoding="utf-8"))
    keys = (
        "experiment_name",
        "split",
        "scales",
        "instances",
        "time_budget_sec_by_scale",
        "execution",
    )
    registered = json.loads(json.dumps(expected))
    if (
        meta["dataset_sha256"] != sha256(dataset)
        or any(cfg[key] != registered[key] for key in keys)
        or [
            dict(
                algorithm=s["algorithm"],
                variant=s["variant"],
                params={**expected.get("shared_params", {}), **s["params"]},
                seeds=expected["execution"]["deterministic_seeds"],
            )
            for s in expected["solvers"]
        ]
        != cfg["solvers"]
    ):
        raise ValueError("Batch differs from the registered heuristic tuning protocol")
    (seed,) = cfg["execution"]["deterministic_seeds"]
    cases = load_cases(dataset, "tune", seed=None)
    validate_official_inputs(meta, cases)
    audit = validate_batch_dir(batch)
    if not audit.passed:
        raise ValueError("Official batch failed independent route or trace validation")
    records = {}
    with (batch / "runs.jsonl").open(encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            key = (row["variant"], row["instance_id"])
            if key in records or (
                row["algorithm"],
                row["scale"],
                row["seed"],
                row["repeat_idx"],
                row["budget_sec"],
            ) != ("heuristic", 25, seed, 0, cfg["time_budget_sec_by_scale"]["25"]):
                raise ValueError(f"Unexpected official tuning record: {key}")
            if row["routes"] is not None and "initial" not in row["stage_snapshots"]:
                raise ValueError(f"Missing insertion snapshot: {row['run_id']}")
            records[key] = row
    expected_pairs = {
        (s["variant"], case.instance.instance_id) for s in cfg["solvers"] for case in cases
    }
    if records.keys() != expected_pairs:
        raise ValueError("Incomplete official tuning pairs")

    evaluations = [
        Evaluation(
            s["variant"],
            s["params"],
            [
                csv_row(
                    records[s["variant"], case.instance.instance_id],
                    case,
                    index,
                    "tune",
                    s["params"],
                )
                for index, case in enumerate(cases, 1)
            ],
        )
        for s in cfg["solvers"]
    ]
    validate_official_traces(batch, records)
    fingerprints = official_solver_fingerprints(meta)
    protocol = json.loads(Path("configs/protocol.json").read_text(encoding="utf-8"))
    config = dict(
        seed=seed,
        budget_sec_by_scale=cfg["time_budget_sec_by_scale"],
        bootstrap_seed=protocol["seeds"]["bootstrap_tune"],
        bootstrap_replicates=protocol["bootstrap_reps"],
        minimum_selection_frequency=protocol["stable_fraction"],
    )
    benchmark = yaml.safe_load(Path("configs/main_benchmark.yaml").read_text(encoding="utf-8"))
    (test_seed,) = benchmark["execution"]["deterministic_seeds"]
    output.mkdir(parents=True, exist_ok=False)
    write_csv(output / "candidate_summary.csv", summaries(evaluations))
    chosen, nominal, frequency = select(evaluations, config, output)
    default = evaluations[0]
    selection = dict(
        study="official",
        source_batch=meta["batch_id"],
        dataset_sha256=meta["dataset_sha256"],
        tuning_runs=audit.total_runs,
        audited_trace_points=audit.trace_points_checked,
        runs_sha256=sha256(batch / "runs.jsonl"),
        experiment_config=config,
        test_execution=dict(
            seed=test_seed, budget_sec_by_scale=benchmark["time_budget_sec_by_scale"]
        ),
        solver_sha256=fingerprints,
        baseline_config_id=default.config_id,
        baseline=default.params,
        selected_config_id=chosen.config_id,
        selected=chosen.params,
        nominal_config_id=nominal.config_id,
        nominal_bootstrap_frequency=frequency,
        selected_vs_default=comparison(chosen, default),
    )
    (output / "selected.json").write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
    from vrptw.analysis.heuristic_tuning_plots import plot_pairs

    plot_pairs(output, default.rows, chosen.rows, "R1G3 registered tuning · default vs. selected")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path("data/dataset.yaml"),
        help="R1G3 dataset index (default: data/dataset.yaml)",
    )
    parser.add_argument("--config", type=Path, default=Path("configs/heuristic_tuning_r1g3.yaml"))
    parser.add_argument("--output", required=True, type=Path, help="New result directory")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--test-selection", type=Path, help="Evaluate a previously locked selection")
    mode.add_argument("--locked-test", type=Path, help="Run only the locked heuristic on test")
    mode.add_argument(
        "--official-batch", type=Path, help="Score the registered shared-runner batch"
    )
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"Output directory already exists: {args.output}")
    if args.test_selection:
        selection = json.loads(args.test_selection.read_text(encoding="utf-8"))
        evaluate_holdout(args.dataset, selection, args.output)
    elif args.locked_test:
        selection = json.loads(args.locked_test.read_text(encoding="utf-8"))
        run_locked_test(args.dataset, selection, args.output)
    elif args.official_batch:
        summarize_official(args.official_batch, args.dataset, args.output)
    else:
        config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
        selection = tune(args.dataset, config, args.output)
        from vrptw.analysis.heuristic_tuning_plots import plot_tuning

        plot_tuning(args.output, selection)
    print(f"Results: {args.output}")


if __name__ == "__main__":
    main()
