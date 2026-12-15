"""Tune the deterministic heuristic on the frozen R1G3 tuning partition."""

from __future__ import annotations

import argparse
import csv
import json
import platform
import random
import re
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import mean, median
from typing import Any

import numpy as np
import yaml

from vrptw.core.data_loader import load_processed_instance, sha256
from vrptw.core.schema import Instance, QuantizationSpec
from vrptw.core.validator import validate_routes
from vrptw.solvers.heuristic.greedy_ls import HeuristicSolver


@dataclass(frozen=True)
class Case:
    instance: Instance
    sha256: str


@dataclass
class Evaluation:
    config_id: str
    params: dict[str, Any]
    rows: list[dict[str, Any]]

    @property
    def feasible_count(self) -> int:
        return sum(row["valid"] for row in self.rows)


def load_cases(dataset: Path, split: str, seed: int) -> list[Case]:
    index = yaml.safe_load(dataset.read_text(encoding="utf-8"))
    if index.get("version") != "R1G3" or index["quantization"] != asdict(QuantizationSpec()):
        raise ValueError("Expected the frozen R1G3 dataset and its integer distance policy")
    expected = {25: 50} if split == "tune" else dict.fromkeys((10, 25, 50, 100), 20)
    partitions = [part for part in index["partitions"] if part["split"] == split]
    if (
        len(partitions) != len(expected)
        or {part["scale"]: part["count"] for part in partitions} != expected
    ):
        raise ValueError(f"Unexpected R1G3 {split} partitions")
    root = dataset.parent
    cases = []
    seen = set()
    for part in partitions:
        scale = part["scale"]
        manifest = root / "manifests" / f"{split}-{scale:03}.yaml"
        if sha256(manifest) != part["sha256"]:
            raise ValueError(f"Manifest checksum mismatch: {manifest}")
        items = yaml.safe_load(manifest.read_text(encoding="utf-8"))
        if len(items) != part["count"]:
            raise ValueError(f"Unexpected manifest size: {manifest}")
        for item in items:
            name = item["instance_id"]
            if not re.fullmatch(r"[A-Z0-9]+", name) or name in seen:
                raise ValueError(f"Invalid or duplicate instance ID: {name}")
            seen.add(name)
            path = root / "processed" / split / f"n{scale}" / f"{name}.json"
            if not path.is_file():
                raise FileNotFoundError(f"Processed {split} instance unavailable: {path}")
            digest = sha256(path)
            if digest != item["json_sha256"]:
                raise ValueError(f"Instance checksum mismatch: {path}")
            instance = load_processed_instance(path)
            if (
                instance.instance_id != name
                or instance.scale != scale
                or instance.num_customers != scale
                or instance.source_sha256 != item["xml_sha256"]
                or instance.quantization != QuantizationSpec()
            ):
                raise ValueError(f"Instance identity mismatch: {path}")
            cases.append(Case(instance, digest))
    cases.sort(key=lambda case: (case.instance.scale, case.instance.instance_id))
    random.Random(seed).shuffle(cases)
    return cases


def evaluate(
    config_id: str, params: dict[str, Any], cases: list[Case], split: str, config: dict[str, Any]
) -> Evaluation:
    solver = HeuristicSolver()
    rows = []
    for order, case in enumerate(cases, 1):
        instance = case.instance
        budgets = config["budget_sec_by_scale"]
        budget = (
            budgets[instance.scale] if instance.scale in budgets else budgets[str(instance.scale)]
        )
        result = solver.solve(instance, budget, config["seed"], params)
        check = validate_routes(instance, result.routes, result.objective_int)
        initial = result.stage_snapshots.get("initial")
        rows.append(
            dict(
                split=split,
                scale=instance.scale,
                instance_id=instance.instance_id,
                order=order,
                input_sha256=case.sha256,
                config_id=config_id,
                params=json.dumps(params, sort_keys=True),
                seed=config["seed"],
                budget_sec=budget,
                status=result.status,
                stop_reason=result.stop_reason,
                valid=check.is_feasible and check.objective_matches_reported is True,
                violations=json.dumps(check.violations),
                objective_int=result.objective_int,
                recomputed_objective_int=check.recomputed_objective_int if result.routes else None,
                num_vehicles=result.num_vehicles,
                time_sec=result.solve_time_sec,
                iterations=result.iterations,
                initial_objective_int=initial.objective_int if initial else None,
                initial_time_sec=initial.elapsed_sec if initial else None,
                initial_routes=json.dumps(initial.routes if initial else None),
                routes=json.dumps(result.routes),
            )
        )
    return Evaluation(config_id, params, rows)


def outcomes(evaluation: Evaluation) -> list[float]:
    return [row["objective_int"] if row["valid"] else np.inf for row in evaluation.rows]


def points(evaluations: list[Evaluation]) -> np.ndarray:
    """Two points for a win and one for a tie, summed against all other configurations."""
    values = np.asarray([outcomes(evaluation) for evaluation in evaluations])
    beats = values[:, None, :] < values[None, :, :]
    ties = values[:, None, :] == values[None, :, :]
    return np.sum(2 * beats + ties, axis=1) - 1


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
    eligible, representative = distinct_profiles(evaluations, default.feasible_count)
    profile_index = {item.config_id: index for index, item in enumerate(eligible)}
    map_points = points(eligible)
    totals = map_points.sum(axis=1)
    nominal_index = int(np.argmax(totals))
    nominal = eligible[nominal_index]
    maps = len(default.rows)
    draws = np.random.default_rng(config["seed"]).multinomial(
        maps, np.full(maps, 1 / maps), size=config["bootstrap_replicates"]
    )
    winners = np.argmax(draws @ map_points.T, axis=1)
    frequencies = np.bincount(winners, minlength=len(eligible)) / len(winners)
    frequency = float(frequencies[nominal_index])
    selected = nominal if frequency >= config["minimum_selection_frequency"] else default
    ranks = []
    for item in evaluations:
        represented_by = representative.get(item.config_id)
        index = profile_index[represented_by] if represented_by is not None else None
        ranks.append(
            dict(
                config_id=item.config_id,
                feasible=item.feasible_count,
                eligible=index is not None,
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
                winner=eligible[int(winner)].config_id,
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
    output.mkdir(parents=True, exist_ok=False)
    cache: dict[str, Evaluation] = {}
    requests = []
    steps: list[dict[str, Any]] = []
    coordinate_scores = []

    def measure(params: dict[str, Any], parameter: str, role: str, step: int) -> Evaluation:
        key = json.dumps(params, sort_keys=True)
        reused = key in cache
        if not reused:
            config_id = f"cfg-{len(cache) + 1:03}"
            cache[key] = evaluate(config_id, params, cases, "tune", config)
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
    write_csv(output / "runs.csv", [row for item in evaluations for row in item.rows])
    write_csv(output / "candidate_summary.csv", summaries(evaluations))
    write_csv(output / "evaluations.csv", requests)
    write_csv(output / "search_steps.csv", steps)
    write_csv(output / "coordinate_scores.csv", coordinate_scores)
    selected, nominal, frequency = select(evaluations, config, output)
    record = dict(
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


def evaluate_holdout(dataset: Path, selection: dict[str, Any], output: Path) -> None:
    if sha256(dataset) != selection["dataset_sha256"]:
        raise ValueError("Selection was frozen against a different dataset index")
    config = selection["experiment_config"]
    cases = load_cases(dataset, "test", config["seed"])
    default = evaluate("default", selection["baseline"], cases, "test", config)
    if selection["selected"] == selection["baseline"]:
        chosen = Evaluation(
            "selected",
            default.params,
            [dict(row, config_id="selected", reused=True) for row in default.rows],
        )
    else:
        chosen = evaluate("selected", selection["selected"], cases, "test", config)
    output.mkdir(parents=True, exist_ok=False)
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
    parser.add_argument(
        "--test-selection", type=Path, help="Evaluate a previously locked selection"
    )
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"Output directory already exists: {args.output}")
    if args.test_selection:
        selection = json.loads(args.test_selection.read_text(encoding="utf-8"))
        evaluate_holdout(args.dataset, selection, args.output)
    else:
        config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
        selection = tune(args.dataset, config, args.output)
        from vrptw.analysis.heuristic_tuning_plots import plot_tuning

        plot_tuning(args.output, selection)
        try:
            evaluate_holdout(args.dataset, selection, args.output / "independent_test")
        except FileNotFoundError as error:
            (args.output / "test_status.json").write_text(
                json.dumps(dict(status="data_unavailable", reason=str(error)), indent=2) + "\n",
                encoding="utf-8",
            )
            print(f"Independent test pending: {error}")
    print(f"Results: {args.output}")


if __name__ == "__main__":
    main()
