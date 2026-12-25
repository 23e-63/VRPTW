"""Run the frozen, serial R1G3 evaluation from the repository root."""

import argparse
import json
import os
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from random import Random

for library in ("OPENBLAS", "MKL", "OMP", "NUMEXPR", "BLIS"):
    os.environ[library + "_NUM_THREADS"] = "1"
os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
os.environ["MPLBACKEND"] = "Agg"

import yaml  # noqa: E402

from scripts import aco_batches as b  # noqa: E402
from scripts.aco_batches import (  # noqa: E402
    DATA,
    EXACT,
    ROOT,
    SCALES,
    aco,
    atomic_json,
    log,
    require,
)
from vrptw.datasets.freeze import verify  # noqa: E402

CONFIG = Path("configs/aco_evaluation.json")
KINDS = ("validation", "ablation")
PROGRESS = ROOT / "progress.json"


def variants(lock, kind, spec):
    ib, mmas = lock["baseline"], lock["params"]
    if kind == "validation":
        return {"ib": ib, "mmas": mmas}
    return {
        key: dict(cfg, max_iterations=spec["iterations"])
        for key, cfg in (
            ("fixed", dict(ib, update_pheromone=False, evaporation_rate=0)),
            ("ib", ib),
            ("mmas", mmas),
        )
    }


def preflight():
    verify()
    lock = aco.locked(aco.LOCK)
    cfg = aco.read(CONFIG)
    protocol = aco.read(aco.PROTOCOL)
    require(
        lock["decision"]["selected"] == "mmas_a10_b20_g00_r01"
        and aco.portable_path(lock["study"]) == "results/tuning/aco_r1g3_final",
        "final MMAS lock",
    )
    require(
        cfg["threads"] == protocol["threads"] == 1
        and cfg["bootstrap_reps"] == protocol["bootstrap_reps"] == 10000
        and cfg["bootstrap_seed"] == protocol["seeds"]["bootstrap_test"]
        and cfg["order_seed"] == protocol["seeds"]["order"],
        "protocol",
    )
    require(
        cfg["validation"] == dict(seeds=lock["seeds"], budget_sec=lock["budgets"]),
        "validation settings",
    )
    ab = yaml.safe_load(Path("configs/ablations/aco_pheromone.yaml").read_text(encoding="utf-8"))
    require(
        cfg["ablation"]
        == dict(
            seeds=ab["execution"]["stochastic_seeds"],
            budget_sec={str(k): v for k, v in ab["time_budget_sec_by_scale"].items()},
            iterations=ab["shared_params"]["max_iterations"],
        ),
        "ablation settings",
    )
    require(
        cfg["ablation"]["iterations"] == 200
        and cfg["ablation"]["seeds"] == [42, 43, 44, 45, 46]
        and cfg["ablation"]["budget_sec"] == {"10": 15, "25": 30, "50": 60, "100": 120},
        "ablation design",
    )
    for k in ("num_ants", "alpha", "beta", "gamma", "initial_pheromone"):
        require(lock["params"][k] == lock["baseline"][k], k)
    maps = {
        i.instance_id: dict(scale=i.scale, sha256=aco.sha256(p))
        for p, i in aco.inputs(DATA, list(SCALES), [], split="test")
    }
    require(Counter(m["scale"] for m in maps.values()) == {n: 20 for n in SCALES}, "test split")
    optima = b.proofs(EXACT, maps)
    require(len(optima) == 80, "proof coverage")
    plan = dict(
        config=cfg,
        dataset=aco.sha256(DATA),
        maps=maps,
        optima=optima,
        proof_checksums=aco.sha256(EXACT / "checksums.json"),
        **aco.fingerprint(),
        solver_hashes=aco.solver_hashes(),
        scripts={
            p.name: aco.sha256(p)
            for p in (
                Path(__file__),
                Path("scripts/aco_batches.py"),
                Path("scripts/repair_aco_timing.py"),
            )
        },
        groups={k: variants(lock, k, cfg[k]) for k in KINDS},
    )
    log("Verified 80 test instances and 80 optima; planned 480 validation and 1200 ablation runs")
    return lock, plan


def schedule(plan, kind, root=ROOT, split="test"):
    spec = plan["config"][kind]
    rng = Random(plan["config"]["order_seed"])
    names = sorted(plan["maps"])
    rng.shuffle(names)
    for m in names:
        scale = plan["maps"][m]["scale"]
        order = list(plan["groups"][kind])
        rng.shuffle(order)
        cfg = aco.batch_config(
            DATA.as_posix(),
            split,
            [scale],
            [m],
            spec["seeds"],
            {scale: spec["budget_sec"][str(scale)]},
            {v: plan["groups"][kind][v] for v in order},
            root / kind / "batches",
        )
        cfg["experiment_name"] = f"{split}_aco_{kind}"
        yield m, cfg


def inspect_stage(root, plan, kind, complete):
    folder = root / kind
    markers = {p.stem for p in (folder / "completed").glob("*.json")}
    require(markers <= set(plan["maps"]), "unexpected completed instances")
    if complete:
        require(markers == set(plan["maps"]), f"incomplete {kind}")
    paths = {}
    seen = set()
    truncated = unknown = 0
    for name, cfg in schedule(plan, kind, root):
        if name not in markers:
            continue
        batch = b.resolve(folder, name)
        require(not (folder / "rejected" / f"{batch.name}.json").exists(), batch)
        rows = b.audit_batch(batch, cfg, plan)
        require(not b.outliers(rows), batch)
        paths[name] = batch
        for r in rows:
            require(r["run_id"] not in seen, r["run_id"])
            seen.add(r["run_id"])
            unknown += r["status"] == "UNKNOWN"
            truncated += kind == "ablation" and r["stop_reason"] == "TIME_LIMIT"
    stats = dict(batches=len(paths), runs=len(seen), unsolved=unknown, truncated=truncated)
    if complete:
        require(len(seen) == (480 if kind == "validation" else 1200), stats)
    return paths, stats


def provenance(root, plan):
    output = {}
    for kind in KINDS:
        folder = root / kind
        accepted = {p.stem: aco.read(p) for p in sorted((folder / "completed").glob("*.json"))}
        rejected = {p.stem: aco.read(p) for p in sorted((folder / "rejected").glob("*.json"))}
        known = {r["batch"] for r in accepted.values()} | set(rejected)
        interrupted = sorted(p.name for p in (folder / "batches").glob("*") if p.name not in known)
        replacements = {}
        for key in [*rejected, *interrupted]:
            m = key.rsplit("_", 1)[-1]
            require(m in plan["maps"], key)
            replacements[key] = accepted.get(m, {}).get("batch")
        output[kind] = dict(
            accepted=accepted, rejected=rejected, interrupted=interrupted, replaced_by=replacements
        )
    atomic_json(root / "provenance/replacement_manifest.json", output)
    return output


def analyze(plan, kinds):
    from scripts.aco_evaluation_report import render, report

    manifest = provenance(ROOT, plan)
    audit = {}
    for kind in kinds:
        paths, stats = inspect_stage(ROOT, plan, kind, True)
        log(f"Validated {kind} {stats}")
        stats.update(
            rejected=len(manifest[kind]["rejected"]),
            interrupted=len(manifest[kind]["interrupted"]),
            duplicates=0,
            invalid_routes=0,
            timing_outliers=0,
        )
        render(ROOT, kind, plan, paths)
        audit[kind] = stats
    if len(kinds) == 2:
        report(ROOT, audit)
    audit["complete"] = len(kinds) == 2
    audit["hashes"] = {
        p.relative_to(ROOT).as_posix(): aco.sha256(p)
        for k in kinds
        for d in ("summary", "figures")
        for p in (ROOT / k / d).iterdir()
        if p.is_file()
    }
    atomic_json(ROOT / "provenance/audit.json", audit)


def update(progress, **fields):
    progress.update(fields, updated=datetime.now().isoformat(timespec="seconds"))
    atomic_json(PROGRESS, progress)


def status():
    if not PROGRESS.exists():
        print("No experiment started")
        return
    p = aco.read(PROGRESS)
    if p["state"] in ("running", "analyzing", "checking"):
        try:
            with b.writer(ROOT, False):
                p["state"] = "interrupted"
        except OSError:
            pass
    if p.get("active"):
        folder = ROOT / p["kind"] / "batches" / p["active"]
        rows = []
        path = folder / "runs.jsonl"
        if path.exists():
            for line in path.read_bytes().splitlines():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    break
        p["current_batch_runs"] = len(rows)
        p["runs_including_pending"] = p["accepted_runs"] + len(rows)
        elapsed = max(0, time.time() - p["started_at"])
        p["remaining_budget_sec"] = max(
            0, p["remaining_budget_sec"] - min(elapsed, p["batch_budget_sec"])
        )
        p["next_or_running"] = p["order"][len(rows) : len(rows) + 1]
    p.pop("order", None)
    print(json.dumps(p, indent=2))


def run(plan, kinds, progress):
    pending = []
    done = runs = 0
    for kind in kinds:
        completed, stats = inspect_stage(ROOT, plan, kind, False)
        done += stats["batches"]
        runs += stats["runs"]
        for m, cfg in schedule(plan, kind):
            if m in completed:
                continue
            n = cfg["scales"][0]
            budget = cfg["time_budget_sec_by_scale"][n]
            pending.append(
                (
                    kind,
                    m,
                    cfg,
                    budget * len(cfg["solvers"]) * len(cfg["execution"]["stochastic_seeds"]),
                )
            )
    remaining = sum(item[-1] for item in pending)
    total = done + len(pending)
    for pos, (kind, m, cfg, budget) in enumerate(pending):
        folder = ROOT / kind

        def started(
            key,
            attempt,
            kind=kind,
            m=m,
            cfg=cfg,
            budget=budget,
            done=done,
            runs=runs,
            remaining=remaining,
        ):
            log(f"{kind} {done + 1}/{total} {m}, attempt {attempt}")
            update(
                progress,
                state="running",
                kind=kind,
                instance=m,
                active=key,
                attempt=attempt,
                started_at=time.time(),
                accepted_batches=done,
                total_batches=total,
                accepted_runs=runs,
                remaining_budget_sec=remaining,
                batch_budget_sec=budget,
                rejected=sum(1 for _ in ROOT.glob("*/rejected/*.json")),
                order=[
                    [s["variant"], seed]
                    for s in cfg["solvers"]
                    for seed in cfg["execution"]["stochastic_seeds"]
                ],
            )

        _, rows = b.run_map(folder, cfg, plan, started)
        runs += len(rows)
        done += 1
        remaining -= budget
        update(
            progress,
            active=None,
            accepted_batches=done,
            accepted_runs=runs,
            remaining_budget_sec=remaining,
        )
        provenance(ROOT, plan)
        if done == total or pending[pos + 1][0] != kind:
            inspect_stage(ROOT, plan, kind, True)
    update(
        progress,
        state="analyzing",
        active=None,
        accepted_batches=done,
        accepted_runs=runs,
        remaining_budget_sec=0,
    )
    complete = [k for k in KINDS if len(list((ROOT / k / "completed").glob("*.json"))) == 80]
    analyze(plan, complete)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--experiment", choices=(*KINDS, "all"))
    for name in ("check", "resume", "status", "analyze"):
        group.add_argument("--" + name, action="store_true")
    args = parser.parse_args()
    if args.status:
        return status()
    if args.check:
        preflight()
        return
    with b.writer(ROOT):
        if args.resume and not PROGRESS.exists():
            parser.error("Nothing to resume")
        if args.analyze:
            lock, plan = preflight()
            require(
                aco.read(ROOT / "experiment_plan.json") == plan
                and aco.read(ROOT / "aco_lock.json") == lock,
                "frozen inputs",
            )
            kinds = [k for k in KINDS if len(list((ROOT / k / "completed").glob("*.json"))) == 80]
            require(kinds, "no completed experiment")
            return analyze(plan, kinds)
        selection = aco.read(PROGRESS)["selection"] if args.resume else args.experiment
        kinds = KINDS if selection == "all" else (selection,)
        progress = dict(selection=selection, pid=os.getpid())
        update(progress, state="checking")
        try:
            lock, plan = preflight()
            env = b.environment(b.pin_performance_core())
            aco.save(ROOT / "experiment_plan.json", plan)
            aco.save(ROOT / "aco_lock.json", lock)
            path = ROOT / "provenance/environment.json"
            if path.exists():
                first = aco.read(path)
                for key in ("cpu", "affinity", "python", "packages"):
                    require(first[key] == env[key], key)
            else:
                aco.save(path, env)
            session = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            aco.save(ROOT / "provenance/sessions" / f"{session}.json", env)
            run(plan, kinds, progress)
            update(progress, state="complete")
            log(f"Completed {selection}")
        except BaseException as error:
            update(progress, state="paused", error=repr(error))
            raise


if __name__ == "__main__":
    main()
