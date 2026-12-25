"""统一 CLI 入口函数（通过 pyproject.toml [project.scripts] 注册为 vrptw-* 命令）。

所有业务模块均在参数解析之后按需延迟导入，确保只安装核心依赖（未装 [analysis]）时，
核心求解与校验命令不受绘图/表格可选依赖影响。
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence


def prepare_data_main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Prepare standardized VRPTW instances.")
    parser.add_argument(
        "--dataset",
        default="data/dataset.yaml",
        help="Path to data/dataset.yaml.",
    )
    parser.add_argument("--split", choices=["tune", "test", "standard"])
    args = parser.parse_args(argv)

    from vrptw.core.data_loader import prepare_dataset

    created = prepare_dataset(dataset_config_path=args.dataset, split=args.split)
    print(f"Prepared {len(created)} instance files.")


def run_batch_main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run a VRPTW experiment batch.")
    parser.add_argument("--config", required=True, help="Path to experiment YAML config.")
    parser.add_argument(
        "--exact-only", action="store_true", help="Run the integer route solver alone."
    )
    parser.add_argument(
        "--batch-id",
        default=None,
        help="Optional explicit batch directory name (must not already exist).",
    )
    args = parser.parse_args(argv)

    from vrptw.experiment.runner import run_experiment_batch

    batch_dir = run_experiment_batch(
        config_path=args.config, batch_id=args.batch_id, exact_only=args.exact_only
    )
    print(f"Batch finished: {batch_dir}")


def verify_exact_n10_main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Verify CP-SAT optimal values against 10-customer DP."
    )
    parser.add_argument(
        "--dataset",
        default="data/dataset.yaml",
        help="Path to data/dataset.yaml.",
    )
    parser.add_argument(
        "--output",
        default="results/n10_exact_check.csv",
        help="Optional CSV output path for verification summary.",
    )
    parser.add_argument(
        "--budget-sec",
        type=float,
        default=30.0,
        help="CP-SAT proof budget per instance in seconds.",
    )
    args = parser.parse_args(argv)

    from vrptw.experiment.exact_verification import verify_dataset_n10

    rows = verify_dataset_n10(
        dataset_config_path=args.dataset,
        output_csv_path=args.output,
        budget_sec=args.budget_sec,
    )
    if not rows:
        print("Error: no n=10 instances were verified.", file=sys.stderr)
        raise SystemExit(1)

    failed = [row for row in rows if not row.passed]
    passed_count = len(rows) - len(failed)
    print(f"Verified {len(rows)} n=10 instances: {passed_count} passed, {len(failed)} failed.")
    if failed:
        for row in failed:
            print(
                f"  FAIL {row.instance_id}: cpsat=({row.cpsat_status.value}, "
                f"obj={row.cpsat_objective_int}, valid={row.cpsat_valid}) vs "
                f"dp=({row.dp_status.value}, obj={row.dp_objective_int}, valid={row.dp_valid})",
                file=sys.stderr,
            )
        raise SystemExit(1)


def validate_batch_main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Independently validate routes in a saved batch.")
    parser.add_argument(
        "--batch-dir",
        required=True,
        help="Path to results/<batch_id> directory.",
    )
    args = parser.parse_args(argv)

    from vrptw.experiment.audit import validate_batch_dir

    summary = validate_batch_dir(batch_dir=args.batch_dir)
    print(
        f"Audit {summary.batch_dir}: total={summary.total_runs}, "
        f"feasible={summary.feasible_runs}, "
        f"unsolved_or_infeasible={summary.unsolved_or_infeasible_runs}, "
        f"invalid_runs={summary.invalid_runs}, "
        f"invalid_traces={summary.invalid_trace_points}/{summary.trace_points_checked}"
    )
    if not summary.passed:
        raise SystemExit(1)


def extract_insertion_vs_ls_main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Extract pure insertion vs +LS ablation from main benchmark runs.jsonl."
    )
    parser.add_argument(
        "--batch-dir",
        required=True,
        help="Path to main benchmark results/<batch_id> directory.",
    )
    parser.add_argument("--output", default=None, help="Optional output file path.")
    args = parser.parse_args(argv)

    from vrptw.analysis.insertion_vs_ls import extract_insertion_vs_ls

    rows = extract_insertion_vs_ls(batch_dir=args.batch_dir, output_path=args.output)
    print(f"Extracted {len(rows)} insertion-vs-LS comparison rows.")


def summarize_tables_main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Summarize VRPTW batch results into tables.")
    parser.add_argument(
        "--batch-dir",
        required=True,
        help="Path to results/<batch_id> directory.",
    )
    parser.add_argument("--output-dir", default=None, help="Optional output directory.")
    args = parser.parse_args(argv)

    from vrptw.analysis.tables import summarize_batch_tables

    rows = summarize_batch_tables(batch_dir=args.batch_dir, output_dir=args.output_dir)
    print(f"Summarized {len(rows)} grouped table rows.")


def plot_convergence_main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Plot anytime convergence curves from traces.jsonl."
    )
    parser.add_argument(
        "--batch-dir",
        required=True,
        help="Path to results/<batch_id> directory.",
    )
    parser.add_argument("--output-dir", default=None, help="Optional figures output directory.")
    args = parser.parse_args(argv)

    from vrptw.analysis.plots import plot_convergence_curves

    paths = plot_convergence_curves(batch_dir=args.batch_dir, output_dir=args.output_dir)
    print(f"Generated {len(paths)} convergence figures.")


def verify_exact_main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Strict dual-optimum check of integer routes and CP-SAT."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--config", default="configs/main_benchmark.yaml")
    mode.add_argument(
        "--performance",
        action="store_true",
        help="Summarize paired runs for the selected split.",
    )
    parser.add_argument("--batch-id")
    args = parser.parse_args(argv)
    from vrptw.experiment.audit import validate_batch_dir
    from vrptw.experiment.exact_verification import verify_exact

    config = "configs/exact_performance.yaml" if args.performance else args.config
    batch, rows = verify_exact(config, args.batch_id)
    print(f"Exact verification output: {batch}")
    for scale in sorted({r.scale for r in rows}):
        group = [r for r in rows if r.scale == scale]
        print(f"n={scale} verified {sum(r.passed for r in group)}/{len(group)}")
    audit = validate_batch_dir(batch)
    for r in rows:
        if not r.passed:
            print(r, file=sys.stderr)
    if not audit.passed or not all(r.passed for r in rows):
        raise SystemExit(1)
    if args.performance:
        from vrptw.experiment.exact_performance import summarize_performance

        summarize_performance(batch)
        print(f"Timing summaries: {batch}/scale_summary.csv")


def plot_exact_main(argv: Sequence[str] | None = None) -> None:
    from pathlib import Path

    parser = argparse.ArgumentParser(
        description="Export figures and tables from audited test runs."
    )
    parser.add_argument("--batch-dir", type=Path, required=True)
    parser.add_argument("--publish", action="store_true", help="Copy PDF and TeX to report/.")
    args = parser.parse_args(argv)
    from vrptw.analysis.exact_figures import export_exact_figures

    print(f"Exact figures: {export_exact_figures(args.batch_dir, args.publish)}")


def tune_aco_main(argv: Sequence[str] | None = None) -> None:
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Screen, refine and rank pure ACO variants.")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--study-dir", type=Path, help="Existing directory resumes audited maps")
    parser.add_argument("--through", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--finalize",
        action="store_true",
        help="After the final stage, audit, save a draft lock in the study directory and plot",
    )
    args = parser.parse_args(argv)
    from vrptw.experiment.aco_tuning import SEARCH, new_root, plan, read, study

    root = args.study_dir or new_root()
    saved = root / "study_config.json"
    spec = read(args.config or (saved if saved.exists() else SEARCH))
    info = plan(spec)
    print(
        f"{info['configurations']} configurations, {info['runs']} runs, "
        f"{info['seconds'] / 3600:.2f} solver hours",
        flush=True,
    )
    if not args.dry_run:
        print(root, flush=True)
        if args.finalize and args.through != 3:
            parser.error("--finalize requires the final stage")
        print(study(root, spec, through=args.through), flush=True)
        if args.finalize:
            freeze_aco_main(["--study-dir", str(root)])
            analyze_aco_main(["--study-dir", str(root)])


def freeze_aco_main(argv: Sequence[str] | None = None) -> None:
    from pathlib import Path

    parser = argparse.ArgumentParser(
        description="Recheck an ACO study and save a draft lock in its directory."
    )
    parser.add_argument("--study-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    from vrptw.experiment.aco_tuning import freeze

    print(freeze(args.study_dir))


def verify_aco_main(argv: Sequence[str] | None = None) -> None:
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Run frozen ACO and baseline on test.")
    parser.add_argument("--lock", type=Path, default=Path("configs/aco_lock.json"))
    args = parser.parse_args(argv)
    from vrptw.experiment.aco_tuning import verify

    print(verify(args.lock))


def analyze_aco_main(argv: Sequence[str] | None = None) -> None:
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Audit and plot ACO studies or comparisons.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--study-dir", type=Path)
    group.add_argument("--batch-dir", type=Path)
    parser.add_argument("--exact-batch", type=Path, help="Optional proven optima for test gaps")
    args = parser.parse_args(argv)
    from vrptw.analysis.aco_plots import analyze_batch, analyze_study

    if args.study_dir:
        analyze_study(args.study_dir)
    else:
        analyze_batch(args.batch_dir, args.exact_batch)
