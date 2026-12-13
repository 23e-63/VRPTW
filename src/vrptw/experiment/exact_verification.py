"""Pair independent DP and CP-SAT runs after both have been validated."""

import csv
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from vrptw.core.schema import Instance, SolveStatus

from .runner import execute, inputs, run_experiment_batch


@dataclass(frozen=True)
class ExactVerificationRow:
    instance_id: str
    cpsat_objective_int: int | None
    dp_objective_int: int | None
    cpsat_status: SolveStatus
    dp_status: SolveStatus
    cpsat_valid: bool
    dp_valid: bool
    objectives_match: bool
    scale: int
    dp_seconds: float
    cpsat_seconds: float
    dp_bound: int | None
    cpsat_bound: int | None
    dp_vehicles: int | None
    cpsat_vehicles: int | None
    seed: int
    repeat_idx: int

    @property
    def passed(self) -> bool:
        return (
            self.cpsat_status == self.dp_status == SolveStatus.OPTIMAL
            and self.cpsat_valid
            and self.dp_valid
            and self.objectives_match
            and self.dp_objective_int is not None
            and self.dp_bound
            == self.dp_objective_int
            == self.cpsat_bound
            == self.cpsat_objective_int
        )


def compare(
    name: str, n: int, dp: dict[str, Any], cp: dict[str, Any], seed: int, idx: int
) -> ExactVerificationRow:
    def valid(row: dict[str, Any]) -> bool:
        check = row["validation"]
        return bool(
            check["is_feasible"]
            and check["objective_matches_reported"]
            and row["num_vehicles"] == check["num_vehicles"]
        )

    a, b = dp["objective_int"], cp["objective_int"]
    return ExactVerificationRow(
        name,
        b,
        a,
        SolveStatus(cp["status"]),
        SolveStatus(dp["status"]),
        valid(cp),
        valid(dp),
        a is not None and a == b,
        n,
        dp["solve_time_sec"],
        cp["solve_time_sec"],
        dp["best_bound_int"],
        cp["best_bound_int"],
        dp["num_vehicles"],
        cp["num_vehicles"],
        seed,
        idx,
    )


def write_csv(path: Path, rows: list[ExactVerificationRow]) -> None:
    if not rows:
        raise ValueError("No comparisons")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[*asdict(rows[0]), "passed"])
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(asdict(row), passed=row.passed))


def verify_cpsat_vs_dp10(
    instance: Instance, budget_sec: float = 60.0, seed: int = 42
) -> ExactVerificationRow:
    if instance.num_customers > 10:
        raise ValueError("Only n <= 10")
    dp, cp = [
        execute(instance, dict(algorithm=a, variant="verification", params={}), seed, budget_sec)[0]
        for a in ("exact_dp", "exact_cpsat")
    ]
    return compare(instance.instance_id, instance.scale, dp, cp, seed, 0)


def verify_dataset_n10(
    dataset_config_path: str | Path,
    output_csv_path: str | Path | None = None,
    budget_sec: float = 60.0,
) -> list[ExactVerificationRow]:
    rows = [
        verify_cpsat_vs_dp10(inst, budget_sec)
        for _, inst in inputs(Path(dataset_config_path), [10], [])
    ]
    if output_csv_path:
        write_csv(Path(output_csv_path), rows)
    return rows


def verify_exact(
    config_path: str | Path, batch_id: str | None = None
) -> tuple[Path, list[ExactVerificationRow]]:
    batch = run_experiment_batch(config_path, batch_id, verify_exact=True)
    paired: dict[tuple[str, int, int, int], dict[str, Any]] = {}
    for line in (batch / "runs.jsonl").read_text().splitlines():
        r = json.loads(line)
        key = (r["instance_id"], r["scale"], r["seed"], r["repeat_idx"])
        pair = paired.setdefault(key, {})
        if r["algorithm"] in pair:
            raise ValueError("Duplicate solver result")
        pair[r["algorithm"]] = r
    rows = [
        compare(name, n, pair["exact_dp"], pair["exact_cpsat"], seed, idx)
        for (name, n, seed, idx), pair in paired.items()
    ]
    write_csv(batch / "exact_check.csv", rows)
    return batch, rows
