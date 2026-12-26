import csv
import json
import shutil
from pathlib import Path

import pytest

from vrptw.analysis import cross_algorithm as ca

REPO_ROOT = Path(__file__).resolve().parents[1]


def _instance_id(scale: int, index: int) -> str:
    return f"R1G3TEST{scale:03d}{index:03d}A01"


def _make_runs() -> tuple[dict[str, dict[str, list[ca.Run]]], dict[str, int], dict[str, int]]:
    optima: dict[str, int] = {}
    scale_of: dict[str, int] = {}
    runs: dict[str, dict[str, list[ca.Run]]] = {key: {} for key, _ in ca.METHODS}
    offsets = {
        "exact_ir": 0,
        "exact_independent": 0,
        "heuristic": 10,
        "lns": 5,
        "aco_mmas": 8,
        "aco_ib": 12,
    }
    vehicles = {
        "exact_ir": 3,
        "exact_independent": 3,
        "heuristic": 3,
        "lns": 3,
        "aco_mmas": 3,
        "aco_ib": 3,
    }
    seeds_by_key = {
        "exact_ir": [42],
        "exact_independent": [42],
        "heuristic": [42],
        "lns": [42, 43, 44],
        "aco_mmas": [42, 43, 44],
        "aco_ib": [42, 43, 44],
    }
    for scale in ca.SCALES:
        for index in range(20):
            inst = _instance_id(scale, index)
            optimum = 1000 + 20 * index + scale
            optima[inst] = optimum
            scale_of[inst] = scale
            for key, _ in ca.METHODS:
                if key == "exact_independent" and scale in {10, 25}:
                    status, stop = "OPTIMAL", "PROVEN_OPTIMAL"
                elif key == "exact_ir":
                    status, stop = "OPTIMAL", "PROVEN_OPTIMAL"
                else:
                    status, stop = (
                        "FEASIBLE",
                        ("LOCAL_OPTIMUM" if key == "heuristic" else "TIME_LIMIT"),
                    )
                runs[key][inst] = [
                    ca.Run(
                        instance_id=inst,
                        scale=scale,
                        objective_int=optimum + offsets[key],
                        num_vehicles=vehicles[key],
                        status=status,
                        stop_reason=stop,
                        seed=seed,
                        budget_sec=float(ca.BUDGETS[scale]),
                    )
                    for seed in seeds_by_key[key]
                ]
    return runs, optima, scale_of


def _env() -> dict[str, str]:
    return {
        "exact": "Apple M6（macOS 27.0，12 核，32 GiB，Python 3.13.18）",
        "heuristic": "AMD64 Family 25 Model 68 Stepping 1（Windows，Python 3.13.18）",
        "lns": "AMD64 Family 25 Model 97 Stepping 2（Windows，Python 3.13.18）",
        "aco": "Intel64 Family 6 Model 183 Stepping 1（Windows，Python 3.12.10）",
        "aco_python": "3.12.10",
        "protocol_python": "3.13.18",
    }


def _write_summaries(root: Path, metrics: dict[str, dict[int, dict[str, float | int]]]) -> None:
    heuristic_dir = root / "results/published/heuristic/r1g3_independent_test"
    lns_dir = root / "results/published/lns/test-shared-init"
    aco_dir = root / "results/published/aco/summary"
    for folder in (heuristic_dir, lns_dir, aco_dir):
        folder.mkdir(parents=True, exist_ok=True)
    with (heuristic_dir / "scale_summary.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=["scale", "runs", "mean_final_distance", "mean_final_vehicles"]
        )
        writer.writeheader()
        for scale in ca.SCALES:
            item = metrics["heuristic"][scale]
            writer.writerow(
                {
                    "scale": scale,
                    "runs": int(item["runs"]),
                    "mean_final_distance": float(item["distance"]),
                    "mean_final_vehicles": float(item["vehicles"]),
                }
            )
    with (lns_dir / "scales.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=["scale", "runs", "mean_final_objective_int", "mean_vehicles"]
        )
        writer.writeheader()
        for scale in ca.SCALES:
            item = metrics["lns"][scale]
            writer.writerow(
                {
                    "scale": scale,
                    "runs": int(item["runs"]),
                    "mean_final_objective_int": float(item["distance"]),
                    "mean_vehicles": float(item["vehicles"]),
                }
            )
    with (aco_dir / "scale_summary.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=["variant", "scale", "runs", "total_distance", "num_vehicles", "gap_pct"],
        )
        writer.writeheader()
        for variant in ("ib", "mmas"):
            key = f"aco_{variant}"
            for scale in ca.SCALES:
                item = metrics[key][scale]
                writer.writerow(
                    {
                        "variant": variant,
                        "scale": scale,
                        "runs": int(item["runs"]),
                        "total_distance": float(item["distance"]),
                        "num_vehicles": float(item["vehicles"]),
                        "gap_pct": float(item["gap_pct"]),
                    }
                )


def test_compute_metrics_uses_instance_and_seed_means() -> None:
    runs, optima, scale_of = _make_runs()
    for index in range(20):
        inst = _instance_id(10, index)
        optima[inst] = 100
        for key, _ in ca.METHODS:
            if key == "lns":
                if index == 0:
                    runs[key][inst] = [
                        ca.Run(inst, 10, 110, 2, "FEASIBLE", "TIME_LIMIT", 42, 30.0),
                        ca.Run(inst, 10, 100, 6, "FEASIBLE", "TIME_LIMIT", 43, 30.0),
                    ]
                else:
                    runs[key][inst] = [
                        ca.Run(inst, 10, 105, 3, "FEASIBLE", "TIME_LIMIT", seed, 30.0)
                        for seed in (42, 43, 44)
                    ]
            else:
                objective = (
                    100
                    if key in {"exact_ir", "exact_independent"}
                    else (110 if key == "heuristic" else (108 if key == "aco_mmas" else 112))
                )
                runs[key][inst] = [
                    ca.Run(
                        inst,
                        10,
                        objective,
                        3,
                        runs[key][inst][0].status,
                        runs[key][inst][0].stop_reason,
                        run.seed,
                        run.budget_sec,
                    )
                    for run in runs[key][inst]
                ]
    metrics = ca.compute_metrics(runs, optima, scale_of)
    assert metrics["lns"][10]["runs"] == 59
    assert metrics["lns"][10]["gap_pct"] == pytest.approx(5.0)
    assert metrics["lns"][10]["vehicles"] == pytest.approx((4.0 + 19 * 3.0) / 20)
    assert metrics["lns"][10]["distance"] == pytest.approx(105.0)


def test_compute_metrics_rejects_infeasible_and_nonpositive_optimum() -> None:
    runs, optima, scale_of = _make_runs()
    inst = _instance_id(25, 0)
    bad = runs["heuristic"][inst][0]
    runs["heuristic"][inst] = [
        ca.Run(
            bad.instance_id,
            bad.scale,
            bad.objective_int,
            bad.num_vehicles,
            "INFEASIBLE",
            bad.stop_reason,
            bad.seed,
            bad.budget_sec,
        )
    ]
    with pytest.raises(ValueError, match="infeasible"):
        ca.compute_metrics(runs, optima, scale_of)

    runs, optima, scale_of = _make_runs()
    optima[_instance_id(25, 0)] = 0
    with pytest.raises(ValueError, match="non-positive optimum"):
        ca.compute_metrics(runs, optima, scale_of)


def test_render_tables_provenance_and_environment() -> None:
    runs, optima, scale_of = _make_runs()
    metrics = ca.compute_metrics(runs, optima, scale_of)
    metrics_table, protocol_table = ca.render_tables(metrics, runs, _env())
    assert r"\label{tab:common:cross}" in metrics_table
    assert "算例内按种子平均" in metrics_table
    assert "上限（s）" in protocol_table
    assert "归档路径" not in protocol_table
    assert "六行合计 960 次运行" in protocol_table
    assert "合计 640 次" in protocol_table
    assert protocol_table.count(r" & 10\,200 ") == 3
    assert protocol_table.count(r" & 30\,600 ") == 3
    assert "80/80" in protocol_table and "240/240" in protocol_table
    assert "Python 3.12.10" in protocol_table
    assert "实验协议指定的 Python" in protocol_table
    assert "单次时限按 10、25、50、100 客户依次为 30、60、120、300 秒" in protocol_table


def test_check_archived_summaries_requires_complete_rows(tmp_path: Path) -> None:
    runs, optima, scale_of = _make_runs()
    metrics = ca.compute_metrics(runs, optima, scale_of)
    _write_summaries(tmp_path, metrics)
    ca.check_archived_summaries(tmp_path, metrics)

    heuristic_csv = tmp_path / "results/published/heuristic/r1g3_independent_test/scale_summary.csv"
    original = heuristic_csv.read_text(encoding="utf-8")
    heuristic_csv.write_text(original.splitlines()[0] + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no data rows"):
        ca.check_archived_summaries(tmp_path, metrics)
    heuristic_csv.write_text(original, encoding="utf-8")

    lns_csv = tmp_path / "results/published/lns/test-shared-init/scales.csv"
    original = lns_csv.read_text(encoding="utf-8")
    lns_csv.write_text("\n".join(original.splitlines()[:-1]) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing scales"):
        ca.check_archived_summaries(tmp_path, metrics)
    lns_csv.write_text(original, encoding="utf-8")

    aco_csv = tmp_path / "results/published/aco/summary/scale_summary.csv"
    original = aco_csv.read_text(encoding="utf-8")
    rows = list(csv.DictReader(original.splitlines()))
    aco_csv.unlink()
    with aco_csv.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows[:-1])
    with pytest.raises(ValueError, match="missing rows"):
        ca.check_archived_summaries(tmp_path, metrics)


def test_environment_metadata_from_published_archives() -> None:
    env = ca.load_environment(REPO_ROOT)
    assert "Apple M6" in env["exact"]
    assert "Python 3.13.18" in env["exact"]
    assert "AMD64 Family 25 Model 68" in env["heuristic"]
    assert "AMD64 Family 25 Model 97" in env["lns"]
    assert "Intel64 Family 6 Model 183" in env["aco"]
    assert env["aco_python"] == "3.12.10"
    assert env["protocol_python"] == "3.13.18"
    assert len({env["exact"], env["heuristic"], env["lns"], env["aco"]}) == 4


def _copy_published_root(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    shutil.copytree(REPO_ROOT / "configs", root / "configs")
    for relpath in (
        "results/published/exact/test",
        "results/published/heuristic/r1g3_independent_test",
        "results/published/lns/test-shared-init",
        "results/published/aco/batches",
        "results/published/aco/summary",
        "report/src/tables/common",
    ):
        shutil.copytree(REPO_ROOT / relpath, root / relpath)
    return root


def test_check_cli_rejects_tampered_copies(tmp_path: Path) -> None:
    root = _copy_published_root(tmp_path)
    assert ca.main(["--root", str(root), "--check"]) == 0

    # A: heuristic scale summary contains only the header row.
    heuristic_csv = root / "results/published/heuristic/r1g3_independent_test/scale_summary.csv"
    original_heuristic = heuristic_csv.read_bytes()
    heuristic_csv.write_text(original_heuristic.decode().splitlines()[0] + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no data rows"):
        ca.main(["--root", str(root), "--check"])
    heuristic_csv.write_bytes(original_heuristic)

    # B: an independent-side row claims OPTIMAL while optimal=False and its bound is open.
    exact_csv = root / "results/published/exact/test/runs.csv"
    original_exact = exact_csv.read_bytes()
    rows = list(csv.DictReader(original_exact.decode().splitlines()))
    fields = list(rows[0])
    changed = False
    for row in rows:
        if row["algorithm"] == "exact_cpsat" and row["status"] == "OPTIMAL":
            row["optimal"] = "False"
            row["best_bound_int"] = str(int(row["objective_int"]) - 1)
            row["gap"] = "0.01"
            changed = True
            break
    assert changed
    with exact_csv.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(ValueError, match="not marked proven"):
        ca.main(["--root", str(root), "--check"])
    exact_csv.write_bytes(original_exact)

    # C: an LNS record carries validation.is_feasible=False.
    lns_runs = root / "results/published/lns/test-shared-init/runs.jsonl"
    original_lns = lns_runs.read_bytes()
    lines = original_lns.decode().splitlines()
    record = json.loads(lines[0])
    record["validation"]["is_feasible"] = False
    lines[0] = json.dumps(record, ensure_ascii=False)
    lns_runs.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="route validation failed"):
        ca.main(["--root", str(root), "--check"])
    lns_runs.write_bytes(original_lns)
    assert ca.main(["--root", str(root), "--check"]) == 0


@pytest.mark.parametrize("suffix", ["algorithm", "protocol"])
def test_check_cli_rejects_stale_tables(tmp_path: Path, suffix: str) -> None:
    root = _copy_published_root(tmp_path)
    target = root / f"report/src/tables/common/r1g3_cross_{suffix}.tex"
    original = target.read_text(encoding="utf-8")
    value = r"1\,315.00" if suffix == "algorithm" else r"30\,600"
    assert value in original
    target.write_text(original.replace(value, "99999", 1), encoding="utf-8")
    with pytest.raises(ValueError, match="missing or stale"):
        ca.main(["--root", str(root), "--check"])
    assert "99999" in target.read_text(encoding="utf-8")
