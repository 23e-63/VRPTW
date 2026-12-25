"""Consolidate the audited R1G3 study without running the solver."""

import argparse
import csv
import json
import shutil
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile

import yaml

from scripts import repair_aco_timing as repair
from vrptw.analysis.aco_plots import analyze_study
from vrptw.experiment import aco_tuning as aco

V1, V2, FINAL = repair.SOURCE, repair.TARGET, repair.FINAL
EXPECTED = {1: 7200, 2: 1200, 3: 750}
LOCK = FINAL / "aco_lock.json"
CSV = FINAL / "summary/all_runs.csv"


def require(condition, context):
    if not condition:
        raise ValueError(f"Archive check failed: {context}")


def copy_verified(src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        tmp = dest.with_suffix(".partial")
        shutil.copyfile(src, tmp)
        require(aco.sha256(tmp) == aco.sha256(src), tmp)
        tmp.replace(dest)
    require(aco.sha256(dest) == aco.sha256(src), dest)


def paired_keys(rows):
    return Counter(
        (r["instance_id"], r["variant"], r["seed"], r["repeat_idx"], r["budget_sec"]) for r in rows
    )


def collect_batch(stage, name, gaps):
    folder = f"stage_{stage}"
    source, target = V2 / folder, FINAL / folder
    original = repair.resolve(V1 / folder, name)
    current = repair.resolve(source, name)
    evidence = aco.read(source / "provenance" / f"{name}.json")
    require(evidence["original"] == repair.receipt(original), original)
    require(evidence["current"] == repair.receipt(current), current)
    require(not (source / "rejected" / f"{current.name}.json").exists(), current)
    old = aco.lines(original / "runs.jsonl")
    rows = aco.lines(current / "runs.jsonl")
    require(repair.outliers(old) == gaps and not repair.outliers(rows), name)
    require(evidence["action"] == ("rerun" if gaps else "import"), name)
    require(paired_keys(old) == paired_keys(rows), name)
    if gaps:
        require(original.name != current.name, name)
    else:
        require(original.name == current.name, name)
        for f in ("runs.jsonl", "traces.jsonl"):
            require(evidence["original"]["hashes"][f] == evidence["current"]["hashes"][f], f)

    meta = aco.read(current / "run_meta.json")
    before = aco.read(original / "run_meta.json")
    require(meta["batch_id"] == current.name, current)
    for cfg in (meta["config"], before["config"]):
        cfg["output_root"] = (target / "batches").as_posix()

    # Solver ordering can differ after the first round was re-ranked.
    def normalized(cfg):
        return dict(cfg, solvers=sorted(cfg["solvers"], key=lambda x: x["variant"]))

    require(normalized(meta["config"]) == normalized(before["config"]), name)
    cfg = yaml.safe_load((source / "configs" / f"{name}.yaml").read_text(encoding="utf-8"))
    cfg["output_root"] = (target / "batches").as_posix()
    expected = json.loads(json.dumps(cfg))
    for solver in expected["solvers"]:
        solver["seeds"] = cfg["execution"]["stochastic_seeds"]
    require(meta["config"] == expected, name)
    repair.prepare_config(target, name, cfg)
    batch = target / "batches" / current.name
    for f in ("runs.jsonl", "traces.jsonl"):
        copy_verified(current / f, batch / f)
    aco.save(batch / "run_meta.json", meta)
    receipt = repair.receipt(batch)
    aco.save(target / "completed" / f"{name}.json", receipt)
    return rows, dict(
        stage=stage,
        instance_id=name,
        runs=len(rows),
        **evidence,
        archived=receipt,
        timing_outliers=gaps,
    )


def export_row(stage, batch, row, params):
    validation = row["validation"]
    require(
        row["status"] == "FEASIBLE"
        and validation["is_feasible"]
        and validation["objective_matches_reported"],
        row["run_id"],
    )
    require(0 < row["solve_time_sec"] <= 2 * row["budget_sec"], row["run_id"])
    require(row["instance_id"] == batch["instance_id"], row["run_id"])
    result = dict(
        stage=stage,
        batch_id=batch["current"]["batch"],
        source_study=V2.name if batch["action"] == "rerun" else V1.name,
        action=batch["action"],
        original_batch_id=batch["original"]["batch"],
    )
    result.update({k: row[k] for k in ("run_id", "instance_id", "scale", "variant", "seed")})
    result.update(params)
    result.update({k: v for k, v in row.items() if k not in ("metadata", "validation")})
    result.update(row["metadata"])
    result.update({f"validation_{k}": v for k, v in validation.items()})
    return {
        k: json.dumps(v, separators=(",", ":")) if isinstance(v, (dict, list)) else v
        for k, v in result.items()
    }


def export_csv(records, destination=None):
    destination = destination or CSV
    keys = {(r["stage"], r["instance_id"], r["variant"], r["seed"]) for r in records}
    require(len(keys) == len(records) == len({r["run_id"] for r in records}), "duplicate runs")
    require(Counter(r["stage"] for r in records) == EXPECTED, "stage counts")
    destination.parent.mkdir(exist_ok=True)
    tmp = destination.with_suffix(".partial")
    with tmp.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    tmp.replace(destination)


def compare_results():
    paths = [
        Path("summary") / f
        for f in ("selected_config.json", "selection.json", "parameter_results.csv")
    ]
    for n in EXPECTED:
        paths.extend(
            Path(f"stage_{n}") / f
            for f in (
                "ranking.csv",
                "ranking.json",
                "pairwise_comparison.csv",
                "promoted.json" if n < 3 else "bootstrap.csv",
            )
        )
    figures = sorted((V2 / "figures").glob("*.csv"))
    require(len(figures) == 6, "V2 figures")
    for f in figures:
        paths.append(f.relative_to(V2))
        for ext in (".pdf", ".png"):
            image = FINAL / "figures" / f.with_suffix(ext).name
            require(image.stat().st_size > 0, image)
    for path in paths:
        require(aco.sha256(V2 / path) == aco.sha256(FINAL / path), path)
    lock = aco.locked(LOCK)
    require(
        dict(lock, study=aco.portable_path(lock["study"]))
        == dict(aco.validate_parameters(aco.read(V2 / "aco_lock.json")), study=FINAL.as_posix()),
        "V2 lock",
    )
    require(
        lock["params"]["strategy"] == "mmas"
        and lock["ranking"][0]["distance"] == 502.06
        and lock["decision"]["frequency"] == 0.9914,
        "winner",
    )
    return {
        p.as_posix(): aco.sha256(FINAL / p)
        for p in [*paths, CSV.relative_to(FINAL), LOCK.relative_to(FINAL)]
    }


def activate(default, backup, final):
    if default.read_bytes().replace(b"\r\n", b"\n") == final.read_bytes().replace(b"\r\n", b"\n"):
        return
    require(aco.sha256(default) == aco.sha256(backup), "default lock changed")
    with NamedTemporaryFile(dir=default.parent, delete=False) as tmp:
        tmp.write(final.read_bytes())
    path = Path(tmp.name)
    try:
        require(aco.sha256(path) == aco.sha256(final), path)
        path.replace(default)
    finally:
        path.unlink(missing_ok=True)


def archive():
    plan = aco.read(V2 / "repair_plan.json")
    require(
        aco.portable_path(plan["source"]) == V1.as_posix() and plan["threshold_multiple"] == 2,
        "repair plan",
    )
    old_lock = repair.original_lock()
    require(aco.sha256(old_lock) == plan["original_lock_sha256"], old_lock)
    require(
        aco.portable_path(aco.validate_parameters(aco.read(old_lock))["study"]) == V1.as_posix(),
        old_lock,
    )
    copy_verified(old_lock, repair.BACKUP)
    for f in ("study_config.json", "candidates.json", "plan.json"):
        require(aco.read(V1 / f) == aco.read(V2 / f), f)
        copy_verified(V2 / f, FINAL / f)
    spec = aco.read(FINAL / "study_config.json")
    require(spec["selection"]["bootstrap_reps"] == 10000, "bootstrap reps")
    maps = sorted(aco.read(FINAL / "plan.json")["maps"])
    params = aco.read(FINAL / "candidates.json")
    require(len(maps) == 50 and len(spec["stages"]) == 3, "study design")
    batches, records = [], []
    for stage in EXPECTED:
        folder = FINAL / f"stage_{stage}"
        outliers = plan["timing_outliers"][str(stage)]
        ids = set()
        for name in maps:
            rows, evidence = collect_batch(stage, name, outliers.get(name, []))
            batches.append(evidence)
            ids.add(evidence["current"]["batch"])
            records.extend(export_row(stage, evidence, r, params[r["variant"]]) for r in rows)
        require({p.name for p in (folder / "batches").iterdir()} == ids, folder)
        require({p.stem for p in (folder / "completed").glob("*.json")} == set(maps), folder)
        repair.log(f"Stage {stage} archived, cumulative runs {len(records)}")
    require(len({b["current"]["batch"] for b in batches}) == 150, "batch ids")
    counts = Counter(b["action"] for b in batches)
    require(counts == {"import": 137, "rerun": 13}, "replacement counts")
    export_csv(records)
    # Both APIs replay completed receipts only. Missing maps fail closed.
    repair.log("Replaying rankings, promotions and bootstrap")
    aco.freeze(FINAL, dest=LOCK)
    repair.log("Rendering figures and comparing statistics with V2")
    analyze_study(FINAL)
    hashes = compare_results()
    manifest = dict(
        source=V2.as_posix(),
        original=V1.as_posix(),
        original_lock_sha256=plan["original_lock_sha256"],
        threshold_multiple=2,
        batch_counts=dict(counts),
        runs=len(records),
        stage_runs={str(k): v for k, v in EXPECTED.items()},
        selection=spec["selection"],
        decision=aco.read(LOCK)["decision"],
        sha256=hashes,
        batches=batches,
    )
    aco.save(FINAL / "provenance/replacement_manifest.json", manifest)
    repair.log(f"Verified {len(batches)} batches, {len(records)} runs: {manifest['decision']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--activate", action="store_true", help="Install the verified lock")
    args = parser.parse_args()
    if not (V2 / "repair_plan.json").exists():
        parser.error(
            "Local V1/V2 inputs required for archival. To replay the published "
            "study use python -m scripts.verify_aco_results"
        )
    archive()
    if args.activate:
        activate(aco.LOCK, repair.BACKUP, LOCK)
        require(aco.locked(aco.LOCK) == aco.read(LOCK), aco.LOCK)
        repair.log(f"Active study: {FINAL}")


if __name__ == "__main__":
    main()
