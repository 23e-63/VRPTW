"""Synthetic four-scale end-to-end figure and report smoke test."""

import json
from itertools import product
from pathlib import Path

import pandas as pd


def synthetic_report(root):
    from scripts.aco_evaluation_report import render, report
    from scripts.run_aco_evaluation import CONFIG, SCALES, aco, variants

    plan = dict(config=aco.read(CONFIG), maps={}, optima={}, groups={})
    audit = {}
    for kind in ("validation", "ablation"):
        groups = variants(aco.read(aco.LOCK), kind, plan["config"][kind])
        plan["groups"][kind] = groups
        paths = {}
        for n, j in product(SCALES, range(2)):
            m = f"dummy_{n}_{j}"
            batch = root / kind / "batches" / m
            batch.mkdir(parents=True, exist_ok=True)
            paths[m] = batch
            plan["maps"][m] = dict(scale=n)
            plan["optima"][m] = n * 10
            rows = []
            traces = []
            for (i, key), (idx, seed) in product(
                enumerate(groups), enumerate(plan["config"][kind]["seeds"])
            ):
                unsolved = i == 0 and j == 0 and idx == 0
                cut = kind == "ablation" and i == 2 and idx == 1 and n == 10
                d = None if unsolved else n * 10 + 10 - i * 3 + j + idx
                uid = f"{m}_{key}_{seed}"
                rows.append(
                    dict(
                        instance_id=m,
                        scale=n,
                        variant=key,
                        run_id=uid,
                        repeat_idx=idx,
                        seed=seed,
                        status="UNKNOWN" if unsolved else "FEASIBLE",
                        routes=None if unsolved else [],
                        stop_reason="TIME_LIMIT" if cut or kind == "validation" else "ITER_LIMIT",
                        budget_sec=15,
                        solve_time_sec=15.01 if cut or kind == "validation" else 1.0 + i,
                        iterations=20 if cut else 200,
                        num_vehicles=None if unsolved else 4,
                        objective_int=d,
                        total_distance=d,
                        validation=dict(
                            is_feasible=not unsolved, objective_matches_reported=not unsolved
                        ),
                        metadata=dict(
                            attempts=200 if cut else 2000,
                            failures=2000 if unsolved else 1,
                            interrupted=0,
                            first_feasible_sec=None if unsolved else 0.01,
                            best_sec=None if unsolved else 0.1,
                        ),
                    )
                )
                if not unsolved:
                    traces.extend(
                        [
                            dict(
                                run_id=uid,
                                iteration=1,
                                objective_int=d + 1,
                                elapsed_sec=0.01,
                                event="first_feasible",
                            ),
                            dict(
                                run_id=uid,
                                iteration=1,
                                objective_int=d,
                                elapsed_sec=0.1,
                                event="improvement",
                            ),
                        ]
                    )
            for filename, items in (("runs", rows), ("traces", traces)):
                (batch / f"{filename}.jsonl").write_text(
                    "".join(json.dumps(x) + "\n" for x in items)
                )
        render(root, kind, plan, paths)
        audit[kind] = dict(truncated=2, rejected=0, interrupted=0)
    report(root, audit)


def test_reports(tmp_path, monkeypatch, repo_root):
    monkeypatch.syspath_prepend(str(repo_root))
    synthetic_report(tmp_path)
    assert len(list(tmp_path.glob("*/figures/*.pdf"))) == 6
    assert len(list(tmp_path.glob("*/figures/*.png"))) == 6
    assert (tmp_path / "evaluation.tex").exists()
    for kind in ("validation", "ablation"):
        sources = tmp_path / kind / "figures/sources.json"
        command = json.loads(sources.read_text(encoding="utf-8"))["command"]
        assert command == "python -m scripts.run_aco_evaluation --analyze"
    df = pd.read_csv(tmp_path / "validation/summary/comparison.csv")
    assert df.iloc[-1].pairs == 20 and df.iloc[-1].score == 1
    subset = pd.read_csv(tmp_path / "ablation/summary/full_budget_sensitivity.csv")
    assert subset.iloc[0].complete_pairs == 8
    curve = pd.read_csv(tmp_path / "ablation/figures/11_convergence.csv")
    assert len(curve) == 2400
    assert curve.query("variant=='mmas' and scale==10").iloc[-1].completed_runs == 8


if __name__ == "__main__":
    synthetic_report(Path(".local/evaluation-preview"))
