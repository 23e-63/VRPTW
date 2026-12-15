"""Balanced factorial contrasts and paired independent validation."""

from itertools import product

import numpy as np

from .aco_ranking import Row, average, divide, interval, metrics, resample, weighted

AXES = ("strategy", "alpha", "beta", "gamma", "evaporation_rate")
INTERACTIONS = (
    ("alpha", "beta"),
    ("alpha", "evaporation_rate"),
    ("beta", "gamma"),
    ("strategy", "evaporation_rate"),
    ("strategy", "gamma"),
)


def effects(data: np.ndarray, params: list[Row], weights: np.ndarray) -> list[Row]:
    """Matched contrasts against the first level, or differences of differences."""
    stats = metrics(data)
    rows = []
    levels = {a: sorted({p[a] for p in params}) for a in AXES}
    for axes in [*((a,) for a in AXES), *INTERACTIONS]:
        others = [a for a in AXES if a not in axes]

        def group(values, axes=axes, others=others):
            ids = [i for i, p in enumerate(params) if tuple(p[k] for k in axes) == values]
            return sorted(ids, key=lambda i: tuple(params[i][k] for k in others))

        base = tuple(levels[a][0] for a in axes)
        for cell in product(*(levels[a] for a in axes)):
            idx = group(cell)
            row: Row = dict(
                factor=" x ".join(axes),
                level=" / ".join(map(str, cell)),
                reference=" / ".join(map(str, base)),
            )
            for key in ("score", "rpd", "feasibility"):
                values = stats[key]
                x = average(values[:, idx], 1)
                if len(axes) == 1:
                    delta = values[:, idx] - values[:, group(base)]
                else:
                    delta = (
                        values[:, idx]
                        - values[:, group((base[0], cell[1]))]
                        - values[:, group((cell[0], base[1]))]
                        + values[:, group(base)]
                    )
                contrast = average(delta, 1)
                row[key] = float(average(x))
                row[key + "_low"], row[key + "_high"] = interval(weighted(weights, x))
                row[key + "_effect"] = float(average(contrast))
                row[key + "_effect_low"], row[key + "_effect_high"] = interval(
                    weighted(weights, contrast)
                )
            rows.append(row)
    return rows


def compare(data: np.ndarray, sizes: list[int], reps: int = 10000, seed: int = 80401) -> list[Row]:
    """Columns are baseline then selected. Sizes must be sorted by stratum."""
    if sizes != sorted(sizes) or data.shape[1] not in (1, 2):
        raise ValueError("Expected sorted strata and baseline with optional challenger")
    if data.shape[1] == 1:
        return []
    a, b = data[:, 0], data[:, 1]
    va, vb = np.isfinite(a), np.isfinite(b)
    paired = va & vb
    wins = (vb & ~va) | (b < a)
    losses = (va & ~vb) | (a < b)
    gain = divide(100 * (a - b), a)
    rows = []
    for n in [*sorted(set(sizes)), 0]:
        idx = np.asarray(sizes) == n if n else np.ones(len(sizes), dtype=bool)
        weights = resample(int(idx.sum()), reps, seed, 1 if n else len(set(sizes)))
        win, loss = int(wins[idx].sum()), int(losses[idx].sum())
        row: Row = dict(
            scale=n or "all",
            maps=int(idx.sum()),
            pairs=int(paired[idx].sum()),
            runs=int(a[idx].size),
            wins=win,
            losses=loss,
            ties=int(a[idx].size) - win - loss,
            gain_maps=int(np.isfinite(gain[idx]).any(axis=1).sum()),
        )
        for key, values in {
            "score": 0.5 + 0.5 * (wins.mean(axis=1) - losses.mean(axis=1)),
            "gain_pct": average(gain, 1),
            "feasibility_delta": vb.mean(axis=1) - va.mean(axis=1),
        }.items():
            row[key] = float(average(values[idx]))
            row[key + "_low"], row[key + "_high"] = interval(weighted(weights, values[idx]))
        row["improvement_supported"] = row["feasibility_delta"] >= 0 and row["score_low"] > 0.5
        rows.append(row)
    return rows


def convergence(rows: list[Row], traces: list[Row], points: list[float]) -> list[Row]:
    history: dict[str, list[Row]] = {}
    for t in traces:
        history.setdefault(t["run_id"], []).append(t)
    result = []
    for name in sorted({r["variant"] for r in rows}):
        runs = [r for r in rows if r["variant"] == name]
        maps = sorted({r["instance_id"] for r in runs})
        for sec in points:
            costs: dict[str, list[int]] = {m: [] for m in maps}
            for r in runs:
                trace = history.get(r["run_id"], [])
                value = next(
                    (t["objective_int"] for t in reversed(trace) if t["elapsed_sec"] <= sec), None
                )
                if value is not None:
                    costs[r["instance_id"]].append(value)
            means = [np.mean(v) for v in costs.values() if v]
            result.append(
                dict(
                    variant=name,
                    seconds=sec,
                    maps=len(means),
                    feasibility=sum(map(len, costs.values())) / len(runs),
                    distance=np.mean(means) if means else np.nan,
                )
            )
    return result
