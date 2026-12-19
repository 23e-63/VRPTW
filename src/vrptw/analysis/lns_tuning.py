"""Select a configuration from a complete R1G3 LNS tuning batch."""

import csv
import json
from collections.abc import Sequence
from itertools import product
from pathlib import Path
from typing import Any

import numpy as np

from vrptw.core.data_loader import entries


def _paired_points(objectives: Sequence[int | None]) -> list[int]:
    # Double the points so a tie is represented exactly.
    return [
        sum(
            1 if a == b else 2 * int(a is not None and (b is None or a < b))
            for j, b in enumerate(objectives)
            if i != j
        )
        for i, a in enumerate(objectives)
    ]


def summarize_lns_tuning(batch_dir: str | Path) -> dict[str, Any]:
    """Write the selection and per-variant CSV after offline route audit."""
    directory = Path(batch_dir)
    protocol = json.loads(Path("configs/protocol.json").read_text())
    meta = json.loads((directory / "run_meta.json").read_text())
    config = meta["config"]
    seeds = protocol["seeds"]["tune"]
    budget = protocol["budget_sec"]["25"]
    modes = ("alternating", "random", "high_distance", "related")
    candidates = {
        f"{mode}_{10 * level}": (mode, level / 10) for mode, level in product(modes, (1, 2, 3))
    }
    entries_by_variant = {entry["variant"]: entry for entry in config["solvers"]}
    if (
        config["experiment_name"] != "tune_lns"
        or config["split"] != "tune"
        or config["scales"] != [25]
        or config["instances"]
        or config["execution"]["num_threads"] != protocol["threads"]
        or config["execution"]["stochastic_seeds"] != seeds
        or len(config["solvers"]) != len(candidates)
        or entries_by_variant.keys() != candidates.keys()
        or config["time_budget_sec_by_scale"] != {"25": budget}
    ):
        raise ValueError("Expected the complete, registered R1G3 LNS tuning batch")
    for variant, entry in entries_by_variant.items():
        params = entry["params"]
        if (
            entry["algorithm"] != "lns"
            or (params["destroy_mode"], params["remove_ratio"]) != candidates[variant]
        ):
            raise ValueError(f"Unexpected candidate parameters for {variant}")

    maps = [row["instance_id"] for row in entries(Path(config["dataset_config"]), "tune", [25])]
    if len(maps) != protocol["allocation"]["tune"]["25"]:
        raise ValueError("Unexpected tuning partition size")
    variants = tuple(candidates)
    expected = set(product(maps, seeds, variants))
    objectives: dict[tuple[str, int, str], int | None] = {}
    timings: dict[tuple[str, int, str], float] = {}
    with (directory / "runs.jsonl").open() as stream:
        for line in stream:
            run = json.loads(line)
            key = (run["instance_id"], run["seed"], run["variant"])
            if (
                key not in expected
                or key in objectives
                or run["algorithm"] != "lns"
                or run["scale"] != 25
                or run["budget_sec"] != budget
            ):
                raise ValueError(f"Unregistered or duplicate tuning run: {key}")
            objective = run["objective_int"]
            if objective is not None and (
                not run["validation"]["is_feasible"]
                or not run["validation"]["objective_matches_reported"]
            ):
                raise ValueError(f"Invalid tuning route: {key}")
            if objective is None and run["status"] not in ("UNKNOWN", "INFEASIBLE"):
                raise ValueError(f"Expected a logged objective or an unsolved status: {key}")
            objectives[key] = objective
            timings[key] = run["solve_time_sec"]
    if objectives.keys() != expected:
        raise ValueError(f"Incomplete tuning batch: {len(objectives)}/{len(expected)} runs")

    points = np.array(
        [
            [_paired_points([objectives[instance_id, seed, v] for v in variants]) for seed in seeds]
            for instance_id in maps
        ]
    ).sum(axis=1)
    totals = points.sum(axis=0)
    repetitions = protocol["bootstrap_reps"]
    rng = np.random.default_rng(protocol["seeds"]["bootstrap_tune"])
    samples = rng.integers(len(maps), size=(repetitions, len(maps)))
    boot_scores = points[samples].sum(axis=1)
    boot_winners = boot_scores == boot_scores.max(axis=1, keepdims=True)
    wins = (boot_winners & (boot_winners.sum(axis=1, keepdims=True) == 1)).sum(axis=0)

    rows: list[dict[str, Any]] = []
    runs_per_variant = len(maps) * len(seeds)
    max_points = 2 * runs_per_variant * (len(variants) - 1)
    for i, variant in enumerate(variants):
        keys = list(product(maps, seeds, (variant,)))
        feasible = [value for key in keys if (value := objectives[key]) is not None]
        rows.append(
            {
                "variant": variant,
                "pair_score": float(totals[i] / max_points),
                "selected_bootstrap_count": int(wins[i]),
                "selected_bootstrap_fraction": float(wins[i] / repetitions),
                "feasible_runs": len(feasible),
                "runs": runs_per_variant,
                "feasible_fraction": len(feasible) / runs_per_variant,
                "mean_feasible_objective_int": float(np.mean(feasible)) if feasible else None,
                "median_solve_time_sec": float(np.median([timings[key] for key in keys])),
            }
        )

    leaders = np.flatnonzero(totals == totals.max())
    leader = int(leaders[0]) if len(leaders) == 1 else None
    default = variants.index("alternating_10")
    selected = default
    reason = "tied_highest_score"
    if leader == default:
        reason = "default_highest_score"
    elif leader is not None:
        if wins[leader] / repetitions < protocol["stable_fraction"]:
            reason = "highest_score_below_bootstrap_threshold"
        elif rows[leader]["feasible_runs"] < rows[default]["feasible_runs"]:
            reason = "highest_score_below_default_feasibility"
        else:
            selected, reason = leader, "highest_score_meets_both_thresholds"

    selection = dict(
        batch_id=meta["batch_id"],
        selected_variant=variants[selected],
        selected_params=entries_by_variant[variants[selected]]["params"],
        highest_scoring_variants=[variants[i] for i in leaders],
        reason=reason,
        default_variant=variants[default],
        bootstrap_repetitions=repetitions,
        bootstrap_seed=protocol["seeds"]["bootstrap_tune"],
        stability_threshold=protocol["stable_fraction"],
        maps=len(maps),
        runs=len(objectives),
    )
    with (directory / "candidate_summary.csv").open("x", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=tuple(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with (directory / "selection.json").open("x", encoding="utf-8") as out:
        json.dump(selection, out, indent=2, allow_nan=False)
        out.write("\n")
    return selection
