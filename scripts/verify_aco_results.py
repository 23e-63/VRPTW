"""Replay the published ACO evidence without starting any optimization."""

import argparse
import json
import math
import shutil
from collections import Counter
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from scripts import run_aco_evaluation as evaluation
from scripts.aco_batches import audit_batch, receipt, require, resolve
from scripts.archive_aco_study import EXPECTED, export_csv, export_row
from vrptw.experiment import aco_tuning as aco
from vrptw.experiment.aco_evidence import ABLATION, TUNING, VALIDATION, check_release

OUT = Path("results/reproduced/aco")
REPRODUCE_COMMAND = "python -m scripts.verify_aco_results --reproduce"
TOL = 1e-10


def compare_tables(actual, expected, label):
    import pandas as pd

    require(set(actual.columns) == set(expected.columns), label)
    actual = actual[expected.columns]
    for key in expected:
        left, right = actual[key], expected[key]
        if pd.api.types.is_float_dtype(right):
            pd.testing.assert_series_equal(
                left,
                right,
                check_exact=False,
                check_dtype=False,
                rtol=TOL,
                atol=TOL,
                obj=f"{label}/{key}",
            )
        else:
            pd.testing.assert_series_equal(left, right, check_exact=True, obj=f"{label}/{key}")


def compare_csv(source, output):
    import pandas as pd

    files = [
        Path(name) for name in aco.read(source / "manifest.json")["files"] if name.endswith(".csv")
    ]
    require(set(files) == {p.relative_to(output) for p in output.rglob("*.csv")}, source)
    for rel in files:
        compare_tables(pd.read_csv(output / rel), pd.read_csv(source / rel), rel)
    return len(files)


class Counts:
    def __init__(self):
        self.ids = set()
        self.batches = set()
        self.traces = 0

    def record(self, batch, rows, name):
        require(batch.name not in self.batches, batch)
        self.batches.add(batch.name)
        for r in rows:
            uid = r["run_id"]
            require(
                uid not in self.ids
                and r["instance_id"] == name
                and uid.startswith(batch.name + "__")
                and r["status"] == "FEASIBLE"
                and r["solve_time_sec"] <= 2 * r["budget_sec"],
                uid,
            )
            self.ids.add(uid)
        self.traces += len(aco.lines(batch / "traces.jsonl"))


def lineage(item, batch):
    raw = item["original"]
    accepted = item["current"]
    require(item["archived"] == receipt(batch) and accepted["batch"] == batch.name, batch)
    for file in ("runs.jsonl", "traces.jsonl"):
        digest = item["archived"]["hashes"][file]
        require(accepted["hashes"][file] == digest, batch)
        if item["action"] == "import":
            require(raw["hashes"][file] == digest, batch)
    replaced = item["action"] == "rerun"
    require((raw["batch"] != batch.name) == replaced == bool(item["timing_outliers"]), batch)
    for gap in item["timing_outliers"]:
        require(
            gap["run_id"].startswith(raw["batch"] + "__") and gap["seconds"] > 2 * gap["budget"],
            batch,
        )


def replay_tuning(output, lock, counts):
    import pandas as pd

    from vrptw.analysis.aco_plots import render_study

    spec = aco.read(TUNING / "study_config.json")
    plan = aco.read(TUNING / "plan.json")
    candidates, base = aco.expand(spec)
    require(
        spec == aco.read(aco.SEARCH)
        and len(candidates) == 72
        and candidates == aco.read(TUNING / "candidates.json"),
        "candidate grid",
    )
    current = aco.plan(spec)
    # Compare today's data and protocol, but audit the runs against their own source.
    require(
        dict(current, source=plan["source"]) == plan
        and aco.source_map(plan["source"]) == aco.source_map(lock["source"]),
        "study plan",
    )
    evidence = aco.read(TUNING / "provenance/replacement_manifest.json")
    items = evidence["batches"]
    require(
        len(items) == 150 and Counter(x["action"] for x in items) == {"import": 137, "rerun": 13},
        "lineage",
    )
    index = {(x["stage"], x["instance_id"]): x for x in items}
    maps = sorted(plan["maps"])
    require(len(maps) == 50 and len(index) == 150, "study coverage")
    names = sorted(candidates)
    all_records = []
    rng = Random(spec["execution"]["order_seed"])
    selection = spec["selection"]
    for i, stage in enumerate(spec["stages"], 1):
        folder = TUNING / f"stage_{i}"
        order = maps.copy()
        rng.shuffle(order)
        seeds = stage["seeds"]
        records = {}
        for name in order:
            variants = names.copy()
            rng.shuffle(variants)
            batch = resolve(folder, name)
            item = index[i, name]
            lineage(item, batch)
            meta = aco.read(batch / "run_meta.json")
            cfg = aco.batch_config(
                spec["dataset"],
                "tune",
                [25],
                [name],
                seeds,
                {25: stage["budget_sec"]},
                {k: candidates[k] for k in variants},
                Path(aco.portable_path(lock["study"])) / folder.name / "batches",
            )
            for solver in cfg["solvers"]:
                solver["seeds"] = seeds
            require(
                aco.batch_paths(meta["config"]) == json.loads(json.dumps(cfg))
                and meta["batch_id"] == batch.name
                and [v["sha256"] for v in meta["inputs"]] == [plan["maps"][name]],
                batch,
            )
            rows = aco.checked(batch, plan)
            counts.record(batch, rows, name)
            require(
                len(rows) == item["runs"] and all(r["stop_reason"] == "TIME_LIMIT" for r in rows),
                batch,
            )
            records[name] = rows
        rows = [r for name in maps for r in records[name]]
        require(len(rows) == EXPECTED[i], folder)
        all_records.extend(
            export_row(i, index[i, r["instance_id"]], r, candidates[r["variant"]]) for r in rows
        )
        data = aco.cube(rows, maps, names, seeds)
        ranking = aco.rank(
            data,
            names,
            base,
            reps=selection["bootstrap_reps"] if i == 3 else 0,
            seed=selection["bootstrap_seed"],
        )
        original = aco.read(folder / "ranking.json")
        compare_tables(pd.DataFrame(ranking), pd.DataFrame(original), folder)
        aco.save(output / folder.name / "ranking.json", ranking)
        if i < 3:
            names = aco.promote(ranking, candidates, base, stage["keep"], i == 1)
            require(names == aco.read(folder / "promoted.json"), folder)
            aco.save(output / folder.name / "promoted.json", names)
        else:
            require(
                lock["batches"] == [p.name for p in aco.batches(folder)]
                and lock["ranking"] == original,
                "frozen finalists",
            )
        print(f"Stage {i}: {len(rows)} runs, {len(ranking)} configurations", flush=True)

    decision = aco.select(ranking, base, selection["min_selection_frequency"])
    params = candidates[decision["selected"]]
    require(
        decision
        == lock["decision"]
        == evidence["decision"]
        == aco.read(TUNING / "summary/selection.json")
        and params == lock["params"] == aco.read(TUNING / "summary/selected_config.json"),
        "independent selection",
    )
    export_csv(all_records, output / "summary/all_runs.csv")
    aco.save(output / "summary/selection.json", decision)
    aco.save(output / "summary/selected_config.json", params)
    render_study(TUNING, output, command=REPRODUCE_COMMAND)
    return dict(
        decision=decision,
        distance=ranking[0]["distance"],
        score=ranking[0]["score"],
        tables=compare_csv(TUNING, output),
    )


def replay_test(output, lock, current, counts):
    import pandas as pd

    from scripts.aco_evaluation_report import render, report

    for root in (VALIDATION, ABLATION):
        check_release(root)
    plan = aco.read(VALIDATION / "experiment_plan.json")
    require(aco.read(VALIDATION / "aco_lock.json") == lock, "evaluation lock")
    for key in ("config", "dataset", "protocol", "maps", "optima", "groups", "proof_checksums"):
        require(plan[key] == current[key], key)
    audit = aco.read(VALIDATION / "provenance/audit.json")
    provenance = aco.read(VALIDATION / "provenance/replacement_manifest.json")
    result = {}
    for kind, root, n in [("validation", VALIDATION, 480), ("ablation", ABLATION, 1200)]:
        paths = {}
        start = len(counts.ids)
        for name, cfg in evaluation.schedule(plan, kind):
            batch = resolve(root, name)
            require(receipt(batch) == provenance[kind]["accepted"][name], batch)
            rows = audit_batch(batch, cfg, plan)
            counts.record(batch, rows, name)
            if kind == "ablation":
                require(
                    all(
                        r["stop_reason"] == "ITER_LIMIT"
                        and r["iterations"] == 200
                        and r["metadata"]["attempts"] == 2000
                        for r in rows
                    ),
                    batch,
                )
            paths[name] = batch
        require(len(paths) == 80 and len(counts.ids) - start == n, kind)
        render(output, kind, plan, paths, command=REPRODUCE_COMMAND)
        tables = compare_csv(root, output / kind)
        df = pd.read_csv(output / kind / "summary/comparison.csv")
        result[kind] = dict(tables=tables, runs=n, overall=df[df.scale == "all"].to_dict("records"))
        print(f"{kind}: {n} runs, {tables} tables verified", flush=True)
    report(output, {k: audit[k] for k in result})
    return result


def verify(output, reproduce=False):
    lock, plan = evaluation.preflight()
    counts = Counts()
    tuning = replay_tuning(output / "tuning", lock, counts)
    results = replay_test(output, lock, plan, counts)
    require(
        (len(counts.batches), len(counts.ids), counts.traces) == (310, 10830, 147087),
        "incomplete study",
    )
    require(
        math.isclose(tuning["score"], 0.8225, abs_tol=TOL)
        and round(tuning["distance"], 2) == 502.06
        and tuning["decision"]["frequency"] == 0.9914,
        "tuning report",
    )
    overall = [r for kind in results.values() for r in kind["overall"]]
    require([round(r["gain_pct"], 2) for r in overall] == [-3.70, 14.25, 8.41], "paper gains")
    summary = dict(
        batches=len(counts.batches),
        runs=len(counts.ids),
        trace_points=counts.traces,
        tuning=tuning,
        **results,
    )
    if reproduce:
        from scripts.aco_paper_figures import chinese_font, render_paper

        summary["paper_font"] = chinese_font()
        if summary["paper_font"]:
            render_paper(
                output / "tuning", output / "validation", output / "ablation", output / "figures"
            )
        else:
            print(
                "Chinese paper plots skipped. Install Noto Sans CJK SC or PingFang SC "
                "and rerun --reproduce. The 12 study plots are available."
            )
    aco.save(output / "verification.json", summary)
    text = [
        "# R1G3 蚁群实验复核",
        "",
        f"核验 {len(counts.batches)} 批、{len(counts.ids)} 条记录和 {counts.traces} 个轨迹点。",
        f"当选配置为 {tuning['decision']['selected']}，"
        f"当选频率 {tuning['decision']['frequency']:.2%}，"
        f"平均距离 {tuning['distance']:.2f}，胜分 {tuning['score']:.4f}。",
        "",
        "| 对照 | 配对数 | 胜分 | 平均改善率 |",
        "|---|---:|---:|---:|",
        *[
            f"| {r['challenger']} vs {r['baseline']} | {r['pairs']} |"
            f" {r['score']:.4f} | {r['gain_pct']:.2f}% |"
            for r in overall
        ],
    ]
    (output / "verification.md").write_text("\n".join(text) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reproduce", action="store_true", help="Export tables and figures as well"
    )
    args = parser.parse_args()
    # No writes to published inputs or local experiment directories. Only promote a complete replay.
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        verify(work, args.reproduce)
        OUT.mkdir(exist_ok=True, parents=True)
        if args.reproduce:
            shutil.copytree(work, OUT, dirs_exist_ok=True)
        else:
            for suffix in ("json", "md"):
                shutil.copyfile(work / f"verification.{suffix}", OUT / f"verification.{suffix}")
    print(f"Verified 310 batches, 10830 runs, 147087 trace points. See {OUT}")


if __name__ == "__main__":
    main()
