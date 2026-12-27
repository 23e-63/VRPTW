"""Reproduce the R1G3 LNS report tables from the audited archives."""

from __future__ import annotations

import argparse
import csv
import json
from collections.abc import Sequence
from itertools import product
from pathlib import Path

import numpy as np

from vrptw.analysis.lns_tuning import _paired_points
from vrptw.core.data_loader import entries, sha256
from vrptw.experiment.audit import validate_batch_dir

VARIANT_NAMES = {
    "alternating": "交替",
    "random": "纯随机",
    "high_distance": "高距离贡献",
    "related": "时空相关",
}


def _table(
    caption: str,
    label: str,
    columns: str,
    header: str,
    rows: Sequence[str],
    note: str,
    *,
    full_width: bool = False,
) -> str:
    return "\n".join(
        [
            r"\begin{table}[!htbp]",
            r"\centering",
            rf"\caption{{{caption}}}\label{{{label}}}",
            r"\small",
            (
                r"\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}" + columns + "@{}}"
                if full_width
                else rf"\begin{{tabular}}{{@{{}}{columns}@{{}}}}"
            ),
            r"\toprule",
            header + r" \\",
            r"\midrule",
            *(row + r" \\" for row in rows),
            r"\bottomrule",
            r"\end{tabular*}" if full_width else r"\end{tabular}",
            rf"\reportnote{{{note}}}",
            r"\end{table}",
            "",
        ]
    )


def export_tuning_tables(batch: Path, tables: Path, sensitivity_csv: Path) -> None:
    audit = validate_batch_dir(batch)
    if not audit.passed or audit.total_runs != 1800 or audit.feasible_runs != 1800:
        raise ValueError("Expected the audited R1G3 LNS tuning batch with 1800 feasible runs")

    meta = json.loads((batch / "run_meta.json").read_text(encoding="utf-8"))
    selection = json.loads((batch / "selection.json").read_text(encoding="utf-8"))
    protocol = json.loads(Path("configs/protocol.json").read_text(encoding="utf-8"))
    config = meta["config"]
    variants = [entry["variant"] for entry in config["solvers"]]
    tuning_seeds = config["execution"]["stochastic_seeds"]
    dataset_path = Path(config["dataset_config"])
    maps = [row["instance_id"] for row in entries(dataset_path, "tune", [25])]
    expected = set(product(maps, tuning_seeds, variants))
    with (batch / "runs.jsonl").open(encoding="utf-8") as stream:
        runs = [json.loads(line) for line in stream]
    objectives = {(r["instance_id"], r["seed"], r["variant"]): r["objective_int"] for r in runs}
    if objectives.keys() != expected or len(objectives) != len(runs):
        raise ValueError("The tuning batch has missing or duplicate map/seed/variant cells")
    with (batch / "candidate_summary.csv").open(encoding="utf-8", newline="") as stream:
        by_variant = {row["variant"]: row for row in csv.DictReader(stream)}

    points = np.array(
        [
            [_paired_points([objectives[m, seed, v] for v in variants]) for seed in tuning_seeds]
            for m in maps
        ]
    ).sum(axis=1)
    total_points = points.sum(axis=0)
    leaders = np.flatnonzero(total_points == total_points.max())
    if len(leaders) != 1 or selection["highest_scoring_variants"] != [variants[leaders[0]]]:
        raise ValueError("Raw route scores and the official leading candidate differ")
    leader = int(leaders[0])
    if not (
        selection["selected_variant"] == selection["default_variant"] == "alternating_10"
        and selection["stability_threshold"] == 0.70
        and variants[leader] == "related_30"
        and by_variant[variants[leader]]["selected_bootstrap_count"] == "4674"
    ):
        raise ValueError("The selected and top-scoring configurations differ from the table note")
    official_seed = protocol["seeds"]["bootstrap_tune"]
    repetitions = protocol["bootstrap_reps"]
    bootstrap_rows = []
    csv_rows = []
    wins_total = 0
    for seed in range(official_seed, official_seed + 6):
        rng = np.random.default_rng(seed)
        samples = rng.integers(len(maps), size=(repetitions, len(maps)))
        scores = points[samples].sum(axis=1)
        first = scores == scores.max(axis=1, keepdims=True)
        unique = first.sum(axis=1) == 1
        counts = (first & unique[:, None]).sum(axis=0)
        ties = int((~unique).sum())
        if seed == official_seed and any(
            count != int(by_variant[name]["selected_bootstrap_count"])
            for name, count in zip(variants, counts, strict=True)
        ):
            raise ValueError("The official bootstrap replay differs from the recorded results")
        wins = int(counts[leader])
        wins_total += wins
        phase = "协议" if seed == official_seed else "补充"
        bootstrap_rows.append(
            rf"{phase} & {seed} & {wins:,}/{repetitions:,} & {wins / repetitions:.2%}".replace(
                "%", r"\%"
            )
        )
        for name, count in zip(variants, counts, strict=True):
            csv_rows.append(
                {
                    "batch_id": meta["batch_id"],
                    "phase": "official" if seed == official_seed else "supplemental",
                    "bootstrap_seed": seed,
                    "resamples": repetitions,
                    "variant": name,
                    "unique_first_count": int(count),
                    "unique_first_fraction": int(count) / repetitions,
                    "first_place_tie_resamples": ties,
                }
            )

    candidate_rows = []
    for name in variants:
        row = by_variant[name]
        mode, ratio = name.rsplit("_", 1)
        display = rf"{VARIANT_NAMES[mode]} + {ratio}\%"
        if name in (selection["selected_variant"], variants[leader]):
            display = rf"\textbf{{{display}}}"
        score = f"{float(row['pair_score']):.4f}"
        rate = f"{100 * float(row['selected_bootstrap_fraction']):.2f}"
        distance = float(row["mean_feasible_objective_int"])
        candidate_rows.append(
            f"{display} & {score} & {distance:.2f} & {rate} & {row['feasible_runs']}/{row['runs']}"
        )
    combined_rate = f"{wins_total / (6 * repetitions):.2%}".replace("%", r"\%")
    bootstrap_rows.append(rf"汇总 & --- & {wins_total:,}/{6 * repetitions:,} & {combined_rate}")

    tables.mkdir(parents=True, exist_ok=True)
    (tables / "r1g3_tuning_candidates.tex").write_text(
        _table(
            "R1G3 调参候选的距离、配对得分与可行性",
            "tab:lns:tuning-candidates",
            "lrrrr",
            r"候选组合 & 配对得分 & 平均总距离 & 重抽当选率（\%） & 可行次数",
            candidate_rows,
            "粗体标出正式保留的默认组合（交替移除 10\\%）和得分最高的组合（时空相关移除 30\\%）。"
            "后者当选率 46.74\\% 低于 70\\% 门槛。配对得分按可获得的总分归一化。"
            "当选率使用协议种子 50401，并列最高分的重抽轮次不计当选。",
        ),
        encoding="utf-8",
    )
    (tables / "r1g3_tuning_bootstrap.tex").write_text(
        _table(
            r"时空相关移除 + 30\% 的按算例重抽结果",
            "tab:lns:tuning-bootstrap",
            "lrrr",
            "类型 & 重抽种子 & 独占第一次数/重抽轮数 & 当选率",
            [row.replace(",", r"\,") for row in bootstrap_rows],
            "六组重抽使用同一批 50 个调参算例，保留每例的全部候选和运行种子。"
            "种子 50401 的当选率用于正式选型，另五组用于检查重抽种子的影响。",
        ),
        encoding="utf-8",
    )
    sensitivity_csv.parent.mkdir(parents=True, exist_ok=True)
    with sensitivity_csv.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(csv_rows[0]))
        writer.writeheader()
        writer.writerows(csv_rows)


def export_test_tables(test: Path, ablation: Path, tables: Path) -> None:
    def scale_rows(directory: Path, expected: int) -> list[dict[str, str]]:
        report = validate_batch_dir(directory)
        if not report.passed or report.total_runs != expected or report.feasible_runs != expected:
            raise ValueError(f"Invalid or incomplete LNS archive: {directory}")
        checksums = json.loads((directory / "checksums.json").read_text(encoding="utf-8"))
        for name in ("runs.jsonl", "traces.jsonl", "scales.csv"):
            if sha256(directory / name) != checksums[name]:
                raise ValueError(f"Archive checksum mismatch: {directory / name}")
        with (directory / "scales.csv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        if [row["scale"] for row in rows] != ["10", "25", "50", "100"]:
            raise ValueError(f"Unexpected test scales: {directory}")
        return rows

    test_rows = scale_rows(test, 240)
    if any(
        (row["maps"], row["runs"], row["feasible_runs"]) != ("20", "60", "60") for row in test_rows
    ):
        raise ValueError("Expected 20 maps and 60 feasible LNS test runs per scale")
    ablation_rows = scale_rows(ablation, 800)
    if any(
        (row["maps"], row["pairs"], row["both_feasible_pairs"]) != ("20", "100", "100")
        for row in ablation_rows
    ):
        raise ValueError("Expected 100 feasible LNS ablation pairs per scale")

    test_cell_rows = [
        f"{row['scale']} & {row['feasible_runs']}/{row['runs']} & "
        f"{float(row['mean_initial_objective_int']):,.2f} & "
        f"{float(row['mean_final_objective_int']):,.2f} & "
        rf"{float(row['mean_distance_reduction_percent']):.2f} & "
        f"{float(row['mean_vehicles']):.2f} & {float(row['median_time_to_best_sec']):.4f}"
        for row in test_rows
    ]
    ablation_cell_rows = [
        f"{row['scale']} & {row['alternating_wins']}/{row['ties']}/{row['random_wins']} & "
        f"{float(row['alternating_mean_distance']):,.2f} & "
        f"{float(row['random_mean_distance']):,.2f} & "
        f"${float(row['mean_distance_delta']):+.2f}$ & "
        rf"${float(row['mean_distance_delta_pct']):+.2f}$"
        for row in ablation_rows
    ]

    tables.mkdir(parents=True, exist_ok=True)
    (tables / "r1g3_independent_test.tex").write_text(
        _table(
            "LNS 独立测试的解质量与首次达到最终距离的用时",
            "tab:lns:independent-test",
            "rrrrrrr",
            r"客户数 & 可行次数 & 平均初解 & 平均终解 & 平均降幅（\%） & 平均车数 & 首达用时（s）",
            [row.replace(",", r"\,") for row in test_cell_rows],
            "距离、降幅和车数先在算例内对三个种子平均，再对算例等权平均。"
            "首达用时取各组 60 次运行的中位数，从求解开始计时。",
            full_width=True,
        ),
        encoding="utf-8",
    )
    (tables / "r1g3_destroy_ablation.tex").write_text(
        _table(
            "R1G3 交替移除与纯随机移除的配对消融",
            "tab:lns:destroy-ablation",
            "rrrrrr",
            r"客户数 & 交替胜/平/负 & 交替均距 & 纯随机均距 & 平均距离差 & 平均相对差（\%）",
            [row.replace(",", r"\,") for row in ablation_cell_rows],
            "差值为交替组减纯随机组。每对的相对差以纯随机组距离为分母。"
            "距离和差值先在算例内对五个种子平均，再对算例等权平均。",
            full_width=True,
        ),
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-dir", type=Path, required=True)
    parser.add_argument("--tables-dir", type=Path, default=Path("report/src/tables/lns"))
    parser.add_argument("--sensitivity-csv", type=Path, required=True)
    parser.add_argument("--test-dir", type=Path)
    parser.add_argument("--ablation-dir", type=Path)
    args = parser.parse_args()
    if (args.test_dir is None) != (args.ablation_dir is None):
        parser.error("--test-dir and --ablation-dir must be supplied together")
    export_tuning_tables(args.batch_dir, args.tables_dir, args.sensitivity_csv)
    if args.test_dir is not None:
        export_test_tables(args.test_dir, args.ablation_dir, args.tables_dir)


if __name__ == "__main__":
    main()
