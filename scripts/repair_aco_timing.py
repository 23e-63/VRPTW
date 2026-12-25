"""Rebuild an ACO study from audited batches, repeating whole maps with timing gaps.

From the repository root: python scripts/repair_aco_timing.py [--check]
Only the derived study is written. Use this same command to resume after interruption.
"""

import argparse
import ctypes
import json
import os
import shutil
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from random import Random

import yaml

from vrptw.experiment import aco_tuning as aco

SOURCE = Path("results/tuning/aco_r1g3_v1")
TARGET = Path("results/tuning/aco_r1g3_v2")
FINAL = Path("results/tuning/aco_r1g3_final")
BACKUP = FINAL / "provenance/aco_lock_v1.json"
FILES = ("run_meta.json", "runs.jsonl", "traces.jsonl")


def original_lock():
    # After publication the project default points to the consolidated study.
    return BACKUP if BACKUP.exists() else aco.LOCK


def log(message):
    print(datetime.now().isoformat(timespec="seconds"), message, flush=True)


def outliers(rows):
    return [
        {"run_id": row["run_id"], "seconds": row["solve_time_sec"], "budget": row["budget_sec"]}
        for row in rows
        if row["solve_time_sec"] > 2 * row["budget_sec"]
    ]


def receipt(batch):
    return {"batch": batch.name, "hashes": {f: aco.sha256(batch / f) for f in FILES}}


def resolve(folder, name):
    saved = aco.read(folder / "completed" / f"{name}.json")
    batch = folder / "batches" / saved["batch"]
    if saved != receipt(batch):
        raise ValueError(f"Receipt mismatch: {batch}")
    return batch


def inspect_source(source, spec):
    info = aco.plan(spec)
    if info != aco.read(source / "plan.json"):
        raise ValueError("Sources, protocol or inputs differ from the original study")
    if aco.expand(spec)[0] != aco.read(source / "candidates.json"):
        raise ValueError("Original candidates changed")
    findings = {}
    seconds = 0
    for i, stage in enumerate(spec["stages"], 1):
        folder = source / f"stage_{i}"
        names = (
            sorted(aco.read(source / "candidates.json"))
            if i == 1
            else aco.read(source / f"stage_{i - 1}" / "promoted.json")
        )
        bad = {}
        for m in sorted(info["maps"]):
            batch = resolve(folder, m)
            rows = aco.checked(batch, info)
            aco.cube(rows, [m], names, stage["seeds"])
            if any(r["budget_sec"] != stage["budget_sec"] for r in rows):
                raise ValueError(f"Wrong budget: {batch}")
            if gaps := outliers(rows):
                bad[m] = gaps
                seconds += len(rows) * stage["budget_sec"]
        findings[str(i)] = bad
        log(f"Stage {i}: {len(bad)} affected maps: {', '.join(bad)}")
    log(f"Planned rerun: {seconds / 60:g} solver minutes before promotion changes or retries")
    return findings


def prepare_config(folder, name, cfg):
    path = folder / "configs" / f"{name}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    if yaml.safe_load(path.read_text(encoding="utf-8")) != cfg:
        raise ValueError(f"Configuration changed: {path}")


def import_batch(original, folder, cfg):
    # Project the original metadata into the new study. Preserve the actual
    # execution order and input evidence, including an exact copy of the old metadata.
    meta = aco.read(original / "run_meta.json")
    actual = meta["config"]
    by_name = {s["variant"]: s for s in actual["solvers"]}
    meta["imported_from"] = original.as_posix()
    meta["original_solver_order"] = list(by_name)
    actual["output_root"] = cfg["output_root"]
    actual["solvers"] = [by_name[s["variant"]] for s in cfg["solvers"]]
    expected = json.loads(json.dumps(cfg))
    for entry in expected["solvers"]:
        entry["seeds"] = cfg["execution"]["stochastic_seeds"]
    if actual != expected or len(actual["solvers"]) != len(by_name):
        raise ValueError(f"Incompatible batch: {original}")
    batch = folder / "batches" / original.name
    batch.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        dest = batch / ("source_run_meta.json" if f == "run_meta.json" else f)
        shutil.copyfile(original / f, dest)
        if aco.sha256(dest) != aco.sha256(original / f):
            raise ValueError(f"Copy mismatch: {dest}")
    aco.save(batch / "run_meta.json", meta)
    return batch


def rerun(folder, name, cfg, info, pos, total):
    for attempt in range(1, 4):
        log(f"{folder.name} rerun {pos}/{total} {name}, attempt {attempt}")
        batch = aco.run_config(folder, name, cfg)
        gaps = outliers(aco.checked(batch, info))
        if not gaps:
            return batch
        aco.save(folder / "rejected" / f"{batch.name}.json", gaps)
        log(f"Rejected {batch.name}: {len(gaps)} runs over twice their budget")
    raise RuntimeError(f"{name}: repeated timing gaps, resume when system is stable")


def repair(source, target, spec, findings):
    info = aco.read(source / "plan.json")
    candidates, baseline = aco.expand(spec)
    for key, value in [("study_config", spec), ("plan", info), ("candidates", candidates)]:
        aco.save(target / f"{key}.json", value)
    aco.save(
        target / "repair_plan.json",
        {
            "source": source.as_posix(),
            "threshold_multiple": 2,
            "timing_outliers": findings,
            "original_lock_sha256": aco.sha256(original_lock()),
        },
    )
    rng = Random(spec["execution"]["order_seed"])
    names = sorted(candidates)
    for i, stage in enumerate(spec["stages"], 1):
        folder, old = target / f"stage_{i}", source / f"stage_{i}"
        maps = sorted(info["maps"])
        rng.shuffle(maps)
        todo = set(findings[str(i)])
        if i > 1 and set(names) != set(aco.read(source / f"stage_{i - 1}" / "promoted.json")):
            log(f"Stage {i}: candidate set changed, all maps require new paired batches")
            todo = set(maps)
        pos = 0
        for m in maps:
            order = names.copy()
            rng.shuffle(order)
            cfg = aco.batch_config(
                spec["dataset"],
                "tune",
                [25],
                [m],
                stage["seeds"],
                {25: stage["budget_sec"]},
                {k: candidates[k] for k in order},
                folder / "batches",
            )
            prepare_config(folder, m, cfg)
            original = resolve(old, m)
            marker = folder / "completed" / f"{m}.json"
            pos += int(m in todo)
            if marker.exists():
                batch = resolve(folder, m)
            elif m in todo:
                batch = rerun(folder, m, cfg, info, pos, len(todo))
            else:
                batch = import_batch(original, folder, cfg)
            rows = aco.checked(batch, info)
            aco.cube(rows, [m], names, stage["seeds"])
            if outliers(rows):
                raise ValueError(f"Unresolved timing outlier: {batch}")
            aco.save(
                folder / "provenance" / f"{m}.json",
                {
                    "original": receipt(original),
                    "current": receipt(batch),
                    "action": "rerun" if m in todo else "import",
                },
            )
            aco.save(marker, receipt(batch))
        decision = aco.study(target, spec, through=i, replay=True)
        log(f"Stage {i} audited: {decision}")
        if i < 3:
            names = decision["promoted"]

    from vrptw.analysis.aco_plots import analyze_study

    analyze_study(target)
    output = target / "aco_lock.json"
    aco.freeze(target, dest=output)
    result = aco.validate_parameters(aco.read(output))
    comparison = {}
    for label, root in [("original", source), ("revised", target)]:
        ranking = aco.read(root / "stage_3/ranking.json")
        comparison[label] = {
            "decision": aco.read(root / "summary/selection.json"),
            "ranking": ranking,
            "baseline_distance": next(r["distance"] for r in ranking if r["variant"] == baseline),
            "promoted": [aco.read(root / f"stage_{i}/promoted.json") for i in (1, 2)],
        }
    aco.save(target / "summary/repair_comparison.json", comparison)
    log(f"Complete. Revised lock: {output}; decision: {result['decision']}")


@contextmanager
def active_session(target):
    target.mkdir(parents=True, exist_ok=True)
    with (target / "writer.lock").open("a+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            request = ctypes.windll.kernel32.SetThreadExecutionState
            if not request(0x80000001):
                log("Could not request temporary automatic sleep prevention")
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            (target / "process.pid").write_text(str(os.getpid()), encoding="ascii")
            yield
        finally:
            if os.name == "nt":
                request(0x80000000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Audit only, without writing")
    args = parser.parse_args()
    spec = aco.read(SOURCE / "study_config.json")
    if aco.validate_parameters(aco.read(original_lock()))["decision"] != aco.read(
        SOURCE / "summary/selection.json"
    ):
        raise ValueError("Original decision changed")
    findings = inspect_source(SOURCE, spec)
    if not args.check:
        with active_session(TARGET):
            repair(SOURCE, TARGET, spec, findings)


if __name__ == "__main__":
    main()
