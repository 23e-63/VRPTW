"""From the delivered repository root: PYTHONPATH=src python /path/to/neighbors.py
Post-hoc check. Enumerate complete routes independently, then compare the actual
insertion and repair functions without running a solver. Positions are zero-based.
"""

import json
import math
from pathlib import Path

from vrptw.core.data_loader import load_processed_instance
from vrptw.solvers._insertion import InsertionPlan
from vrptw.solvers.lns.repair import repair_most_constrained_first

key = "R1G3TEST010013A01"
path = Path(f"data/processed/test/n10/{key}.json")
inst = load_processed_instance(path)
raw = json.loads(path.read_text())
nodes = raw["nodes"]
d = [[math.floor(math.hypot(a["x"] - b["x"], a["y"] - b["y"]) + 0.5) for b in nodes] for a in nodes]
assert d == raw["distance_matrix_int"]


def records(directory):
    f = Path("results/published") / directory / "runs.jsonl"
    return [r for r in map(json.loads, f.read_text().splitlines()) if r["instance_id"] == key]


heur = records("heuristic/r1g3_independent_test")
lns = records("lns/test-shared-init")
assert len(heur) == 1 and sorted(r["seed"] for r in lns) == [42, 43, 44]
assert all(r["metadata"]["remove_count"] == 1 for r in lns)
start = heur[0]["stage_snapshots"]["initial"]["routes"]
for row in heur + lns:
    initial = row["stage_snapshots"]["initial"]
    assert initial["routes"] == start and initial["objective_int"] == row["objective_int"] == 389
    print(
        row["algorithm"],
        row["seed"],
        row["stop_reason"],
        row["iterations"],
        "iterations",
    )
print(key, start)


def replay(routes):
    assert sorted(sum(routes, [])) == list(range(1, 11))
    assert all(routes) and len(routes) <= raw["max_vehicles"]
    total = 0
    for route in routes:
        prev, load, t = 0, 0, nodes[0]["ready_time_int"]
        for i in route + [0]:
            node = nodes[i]
            load += node["demand"]
            total += d[prev][i]
            t = max(node["ready_time_int"], t + d[prev][i])
            if t > node["due_date_int"] or load > raw["vehicle_capacity"]:
                return None
            t += node["service_time_int"]
            prev = i
    return total


assert replay(start) == 389
pending = [start]
seen = []
while pending:
    routes = pending.pop()
    if routes in seen:
        continue
    seen.append(routes)
    base = replay(routes)
    print("State", len(seen), routes, base)
    counts = dict(tried=0, restored=0, better=0, other_equal=0, worse=0, new_feasible=0)
    for i in range(1, 11):
        parts = [[j for j in r if j != i] for r in routes]
        parts = [r for r in parts if r]
        trials = []
        for k, r in enumerate(parts + ([[]] if len(parts) < raw["max_vehicles"] else [])):
            for pos in range(len(r) + 1):
                cand = parts[:k] + [r[:pos] + [i] + r[pos:]] + parts[k + 1 :]
                val = replay(cand)
                counts["tried"] += 1
                if val is None:
                    continue
                counts["new_feasible"] += int(k == len(parts))
                kind = (
                    "restored"
                    if sorted(cand) == sorted(routes)
                    else ("better" if val < base else "other_equal" if val == base else "worse")
                )
                counts[kind] += 1
                trials.append((val, k, pos, kind, cand))
        val, k, pos, kind, chosen = min(trials)
        assert sum(t[3] == "restored" for t in trials) == 1
        n, choice = InsertionPlan(inst, parts).best_insertion(i)
        ok, actual, actual_val = repair_most_constrained_first(inst, parts, [i])
        assert (
            ok
            and n == len(trials)
            and choice[1:] == (k, pos)
            and (actual_val, actual) == (val, chosen)
        )
        print(
            i,
            "feasible (distance,route,position,type)",
            [t[:4] for t in trials],
            "chosen",
            kind,
            k,
            pos,
        )
        if val == base and actual not in seen:
            pending.append(actual)
    print(counts)
print("Equal-cost ordered states reachable by deterministic repair:", len(seen))
