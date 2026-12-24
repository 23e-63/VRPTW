"""Plots and per-map comparisons for the R1G3 heuristic tuning experiment."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

from matplotlib import pyplot as plt


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _save(figure: plt.Figure, output: Path, name: str) -> None:
    figure.savefig(output / f"{name}.png", dpi=220)
    plt.close(figure)


def _label(value: Any) -> str:
    if isinstance(value, list):
        names = {"two_opt": "2-opt", "relocate": "Relocate", "swap": "Swap"}
        return "\n".join(names[name] for name in value)
    return "Unlimited" if value is None else str(value)


def plot_tuning(
    batch: Path,
    selection: dict[str, Any],
    *,
    output_dir: Path | None = None,
    write_comparison: bool = True,
) -> None:
    requests = _read(batch / "evaluations.csv")
    summary = {row["config_id"]: row for row in _read(batch / "candidate_summary.csv")}
    choices = {
        row["parameter"]: row
        for row in _read(batch / "search_steps.csv")
        if row["action"] == "coordinate_choice"
    }
    rows = _read(batch / "runs.csv")
    baseline = [row for row in rows if row["config_id"] == selection["baseline_config_id"]]
    selected = [row for row in rows if row["config_id"] == selection["selected_config_id"]]
    if not choices or not baseline or not selected:
        raise ValueError(f"Incomplete tuning results in {batch}")
    output = batch if output_dir is None else output_dir
    output.mkdir(parents=True, exist_ok=True)
    figure, axes = plt.subplots(
        1, len(choices), figsize=(12.1, 3.95), sharey=True, squeeze=False, layout="constrained"
    )
    for axis, (name, choice) in zip(axes[0], choices.items(), strict=True):
        candidates = {row["value"]: row for row in requests if row["parameter"] == name}
        chosen = choice["selected_value"]
        if chosen not in candidates:
            candidates[chosen] = {"config_id": choice["selected_id"], "role": "incumbent"}
        if name == "max_moves":
            candidates = dict(
                sorted(
                    candidates.items(),
                    key=lambda pair: (
                        json.loads(pair[0]) is None,
                        json.loads(pair[0]) or 0,
                    ),
                )
            )
            values = [json.loads(key) for key in candidates]
            finite = [value for value in values if value is not None]
            positions = [
                value if value is not None else max(finite, default=0) + 8 for value in values
            ]
        else:
            positions = list(range(len(candidates)))
        supplemental = False
        for x, (value, row) in zip(positions, candidates.items(), strict=True):
            extra = row["role"] == "discarded_midpoint"
            y = float(summary[row["config_id"]]["left_win_score"])
            axis.scatter(
                x,
                y,
                marker="^" if extra else "o",
                color="#c45a28" if extra else "#287b86",
                s=40,
                zorder=3,
                label="Supplemental probe" if extra and not supplemental else None,
            )
            supplemental |= extra
            if value == chosen:
                axis.scatter(
                    x,
                    y,
                    s=140,
                    facecolors="none",
                    edgecolors="#152d48",
                    linewidths=1.4,
                    zorder=4,
                    label="Coordinate choice",
                )
        axis.set_xticks(positions, [_label(json.loads(value)) for value in candidates], fontsize=8)
        if name == "max_moves":
            axis.tick_params(axis="x", labelrotation=42)
        axis.set_title(
            {
                "local_search_ops": "Neighborhood order",
                "move_selection": "Move selection",
                "max_moves": "Accepted move limit",
            }[name]
        )
        axis.axhline(0.5, linestyle="--", linewidth=1, color="#77838b", zorder=0)
        axis.set_ylim(-0.02, 1.02)
        axis.grid(axis="y", alpha=0.23)
        axis.legend(loc="lower left", frameon=False, fontsize=8)
        axis.spines[["top", "right"]].set_visible(False)
    axes[0][0].set_ylabel("Paired win score vs. default")
    figure.suptitle("R1G3 heuristic tuning · 50 shared maps")
    _save(figure, output, "parameter_search")

    plot_pairs(
        output,
        baseline,
        selected,
        "R1G3 tuning maps · default vs. selected",
        write_comparison=write_comparison,
    )


def plot_pairs(
    output: Path,
    baseline: list[dict[str, Any]],
    selected: list[dict[str, Any]],
    title: str,
    *,
    write_comparison: bool = True,
) -> None:
    baseline_by_case = {(r["scale"], r["instance_id"]): r for r in baseline}
    pairs = []
    for chosen in selected:
        key = (chosen["scale"], chosen["instance_id"])
        default = baseline_by_case[key]
        valid_default = default["valid"] in (True, "True")
        valid_selected = chosen["valid"] in (True, "True")
        before = int(default["objective_int"]) if valid_default else None
        after = int(chosen["objective_int"]) if valid_selected else None
        pairs.append(
            dict(
                scale=int(chosen["scale"]),
                instance_id=chosen["instance_id"],
                default_valid=valid_default,
                selected_valid=valid_selected,
                default_distance=before,
                selected_distance=after,
                distance_delta=after - before if before is not None and after is not None else None,
                default_ms=1000 * float(default["time_sec"]),
                selected_ms=1000 * float(chosen["time_sec"]),
            )
        )
    if write_comparison:
        with (output / "paired_comparison.csv").open(
            "w", encoding="utf-8-sig", newline=""
        ) as handle:
            writer = csv.DictWriter(handle, fieldnames=list(pairs[0]))
            writer.writeheader()
            writer.writerows(pairs)

    feasible = sorted(row["distance_delta"] for row in pairs if row["distance_delta"] is not None)
    figure, (distance, timing) = plt.subplots(1, 2, figsize=(10.6, 3.65), layout="constrained")
    positions = range(1, len(feasible) + 1)
    colors = ["#287b86" if delta < 0 else "#c45a28" for delta in feasible]
    distance.bar(positions, feasible, color=colors)
    distance.scatter(
        [i for i, delta in enumerate(feasible, 1) if delta == 0],
        [0] * feasible.count(0),
        s=9,
        color="#667382",
        zorder=3,
    )
    distance.axhline(0, color="#77919c", linewidth=0.8)
    distance.set_xlabel("Common feasible maps, sorted by change")
    distance.set_ylabel("Selected − default distance")
    distance.set_title(f"Distance · {len(feasible)}/{len(pairs)} paired maps")
    default_ms = [row["default_ms"] for row in pairs]
    selected_ms = [row["selected_ms"] for row in pairs]
    timing.scatter(default_ms, selected_ms, color="#287b86", s=22, alpha=0.8)
    minimum, maximum = min(default_ms + selected_ms), max(default_ms + selected_ms)
    timing.plot([minimum, maximum], [minimum, maximum], color="#667382", linestyle="--")
    timing.set(
        xscale="log",
        yscale="log",
        xlabel="Default (ms)",
        ylabel="Selected (ms)",
        title="Solver time per map",
    )
    for axis in (distance, timing):
        axis.grid(alpha=0.2)
        axis.spines[["top", "right"]].set_visible(False)
    figure.suptitle(title)
    _save(figure, output, "paired_comparison")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-dir", required=True, type=Path, help="Completed R1G3 tuning batch")
    parser.add_argument("--output-dir", type=Path, help="PNG destination (defaults to batch dir)")
    args = parser.parse_args()
    output = args.output_dir if args.output_dir is not None else args.batch_dir
    plt.switch_backend("Agg")
    try:
        selection = json.loads((args.batch_dir / "selected.json").read_text(encoding="utf-8"))
        plot_tuning(args.batch_dir, selection, output_dir=output, write_comparison=False)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"PNG plots: {output}")


if __name__ == "__main__":
    main()
