"""Map-paired ACO scores. Axes are map, configuration and seed, in that order."""

from itertools import product
from typing import Any

import numpy as np

Row = dict[str, Any]


def cube(rows: list[Row], maps: list[str], names: list[str], seeds: list[int]) -> np.ndarray:
    data = np.full((len(maps), len(names), len(seeds)), np.nan)
    todo = set(product(maps, names, seeds))
    if not todo or len(todo) != data.size:
        raise ValueError("Empty or duplicate experiment axes")
    for r in rows:
        m, c, s = key = r["instance_id"], r["variant"], r["seed"]
        if key not in todo:
            raise ValueError(f"Duplicate or unexpected result {key}")
        todo.remove(key)
        value = r["objective_int"]
        if r["status"] == "UNKNOWN" and value is None and r["routes"] is None:
            continue
        if (
            r["status"] != "FEASIBLE"
            or type(value) is not int
            or value < 0
            or not r["validation"]["is_feasible"]
            or not r["validation"]["objective_matches_reported"]
        ):
            raise ValueError(f"Invalid result {key}")
        data[maps.index(m), names.index(c), seeds.index(s)] = value
    if todo:
        raise ValueError(f"Missing {len(todo)} runs")
    return data


def pairwise(data: np.ndarray) -> np.ndarray:
    # Both failures compare equal. No artificial penalty distance enters RPD.
    x = np.where(np.isfinite(data), data, np.inf)
    left, right = x[:, :, None, :], x[:, None, :, :]
    return np.asarray(((left < right) + 0.5 * (left == right)).mean(axis=-1))


def divide(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.asarray(np.divide(a, b, out=np.full_like(a, np.nan, dtype=float), where=b > 0))


def average(x: np.ndarray, axis: int = 0) -> np.ndarray:
    return divide(np.nansum(x, axis=axis), np.isfinite(x).sum(axis=axis))


def metrics(data: np.ndarray) -> dict[str, np.ndarray]:
    k = data.shape[1]
    count = np.isfinite(data).sum(axis=2)
    mean = average(data, 2)
    reference = np.where(np.isfinite(data), data, np.inf).min(axis=(1, 2))[:, None]
    deviation = np.nansum((data - mean[:, :, None]) ** 2, axis=2)
    return {
        "score": (pairwise(data).sum(axis=2) - 0.5) / (k - 1) if k > 1 else np.full_like(mean, 0.5),
        "feasibility": count / data.shape[2],
        "rpd": divide(100 * (mean - reference), reference),
        "cv": divide(100 * np.sqrt(divide(deviation, count - 1)), mean),
        "distance": mean,
    }


def resample(n: int, reps: int, seed: int, strata: int = 1) -> np.ndarray:
    """Map multiplicities, keeping all configurations and seeds together."""
    rng = np.random.default_rng(seed)
    size = n // strata
    if not size or n % strata:
        raise ValueError("Expected equal-sized strata")
    return np.hstack(
        [rng.multinomial(size, np.full(size, 1 / size), size=reps) for _ in range(strata)]
    )


def weighted(weights: np.ndarray, x: np.ndarray) -> np.ndarray:
    return divide(weights @ np.nan_to_num(x), weights @ np.isfinite(x).astype(float))


def interval(values: np.ndarray) -> tuple[float | None, float | None]:
    valid = values[np.isfinite(values)]
    if not valid.size:
        return None, None
    lo, hi = np.percentile(valid, [2.5, 97.5])
    return float(lo), float(hi)


def rank(
    data: np.ndarray, names: list[str], baseline: str, *, reps: int = 0, seed: int = 50401
) -> list[Row]:
    stats = metrics(data)
    weights = np.vstack((np.ones(len(data)), resample(len(data), reps, seed)))
    means = {key: weighted(weights, arr) for key, arr in stats.items()}
    # Integer half-wins avoid floating point differences when two scores tie.
    wins = weights @ np.rint(stats["score"] * 2 * data.shape[2] * (len(names) - 1))
    feasible = weights @ np.isfinite(data).sum(axis=2)
    prefer = sorted(range(len(names)), key=lambda j: (names[j] != baseline, names[j]))
    tie = np.broadcast_to(np.argsort(prefer), wins.shape)
    order = np.lexsort((tie, means["cv"], means["rpd"], -feasible, -wins), axis=1)
    result = []
    for j in order[0]:
        row: Row = {"variant": names[j]}
        for key, values in means.items():
            row[key] = float(values[0, j]) if np.isfinite(values[0, j]) else None
            row[key + "_maps"] = int(np.isfinite(stats[key][:, j]).sum())
        if reps:
            row["frequency"] = float(np.mean(order[1:, 0] == j))
            row["score_low"], row["score_high"] = interval(means["score"][1:, j])
        result.append(row)
    return result


def select(ranking: list[Row], baseline: str, threshold: float) -> Row:
    best = ranking[0]
    default = next(r for r in ranking if r["variant"] == baseline)
    if best == default:
        reason = "baseline_ranked_first"
    elif best["frequency"] < threshold:
        reason = "unstable_ranking"
    elif best["feasibility"] < default["feasibility"]:
        reason = "lower_feasibility"
    else:
        reason = "stable_winner"
    return {
        "selected": best["variant"] if reason == "stable_winner" else baseline,
        "reason": reason,
        "leader": best["variant"],
        "frequency": best["frequency"],
    }
