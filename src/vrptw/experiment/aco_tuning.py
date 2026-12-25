"""Reproducible, resumable ACO races. One immutable batch per map and stage."""

import hashlib
import json
import math
from dataclasses import asdict
from datetime import datetime
from itertools import product
from pathlib import Path
from random import Random
from typing import Any

from vrptw.analysis.aco_ranking import Row, cube, rank, select
from vrptw.core.data_loader import sha256
from vrptw.solvers.aco.config import ACOConfig

from .aco_evidence import official_lock
from .aco_trace import validate_traces
from .audit import validate_batch_dir
from .runner import inputs, run_experiment_batch

PROTOCOL = Path("configs/protocol.json")
SEARCH = Path("configs/tuning/aco_search.json")
LOCK = Path("configs/aco_lock.json")


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, allow_nan=False, indent=2, sort_keys=True) + "\n"
    if path.exists():
        if read(path) != data:
            raise ValueError(f"Study artifact changed: {path}")
        return
    tmp = path.with_suffix(".partial")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def lines(path: Path) -> list[Row]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def name(cfg: ACOConfig) -> str:
    def code(v: float) -> str:
        return (
            f"{round(v * 10):02}" if v * 10 == round(v * 10) else format(v, "g").replace(".", "p")
        )

    return (
        f"{cfg.strategy}_a{code(cfg.alpha)}_b{code(cfg.beta)}"
        f"_g{code(cfg.gamma)}_r{code(cfg.evaporation_rate)}"
    )


def expand(spec: Row) -> tuple[dict[str, Row], str]:
    if (
        type(spec["execution"]["order_seed"]) is not int
        or spec["split"] != "tune"
        or spec["scales"] != [25]
        or spec["execution"]["num_threads"] != 1
    ):
        raise ValueError("Single-thread tuning requires tune/25")
    fixed, grid = spec["fixed_params"], spec["search_space"]
    if set(grid) != {"strategy", "alpha", "beta", "gamma", "evaporation_rate"}:
        raise ValueError("Unexpected search axes")
    default = ACOConfig(**fixed, **spec["baseline"])
    if default != ACOConfig():
        raise ValueError("Keep the project baseline")
    candidates = {}
    for values in product(*grid.values()):
        cfg = ACOConfig(**fixed, **dict(zip(grid, values, strict=True)))
        if name(cfg) in candidates:
            raise ValueError("Duplicate candidate ID")
        candidates[name(cfg)] = asdict(cfg)
    if name(default) not in candidates or len(spec["stages"]) != 3:
        raise ValueError("Missing baseline or stage")
    n = len(candidates)
    groups = len(grid["strategy"])
    for i, stage in enumerate(spec["stages"]):
        keep, seeds, budget = stage["keep"], stage["seeds"], stage["budget_sec"]
        if not (
            type(keep) is int
            and 0 < keep <= n
            and seeds
            and len(seeds) == len(set(seeds))
            and all(type(s) is int for s in seeds)
            and 0 < budget < math.inf
        ):
            raise ValueError("Invalid stage budget, seeds or promotion count")
        if (i == 0 and keep % groups) or (i == 1 and keep < groups + 1) or (i == 2 and keep != 1):
            raise ValueError("Invalid strategy quota")
        n = keep
    sel = spec["selection"]
    if (
        sel["method"] != "paired_win_score"
        or type(sel["bootstrap_seed"]) is not int
        or type(sel["bootstrap_reps"]) is not int
        or sel["bootstrap_reps"] < 1
        or not 0 < sel["min_selection_frequency"] <= 1
    ):
        raise ValueError("Invalid selection policy")
    return candidates, name(default)


def promote(
    ranking: list[Row], candidates: dict[str, Row], baseline: str, keep: int, first: bool
) -> list[str]:
    ordered = [row["variant"] for row in ranking]
    groups = sorted({candidates[k]["strategy"] for k in ordered})
    picked = [baseline]
    for group in groups:
        members = [k for k in ordered if candidates[k]["strategy"] == group]
        if first:
            quota = keep // len(groups) - int(baseline in members)
            picked.extend([k for k in members if k != baseline][:quota])
        elif members[0] != baseline:
            picked.append(members[0])
    return list(dict.fromkeys(picked + ordered))[:keep]


def solver_hashes() -> dict[str, str]:
    # A teammate may implement another algorithm between tuning and the main benchmark.
    # Check the solver and common model independently of the rest of the repository.
    root = Path(__file__).resolve().parents[1]
    files = [p for folder in ("core", "solvers/aco") for p in (root / folder).glob("*.py")]
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(
            p.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()
        for p in files
    }


def portable_path(value: str) -> str:
    """Compare path fields across platforms without changing archived bytes."""
    return value.replace("\\", "/")


def source_map(files: dict[str, str]) -> dict[str, str]:
    result = {portable_path(k): v for k, v in files.items()}
    if len(result) != len(files):
        raise ValueError("Ambiguous archived source path")
    return result


def batch_paths(cfg: Row) -> Row:
    return {
        k: portable_path(v) if k in {"dataset_config", "output_root"} else v for k, v in cfg.items()
    }


def fingerprint() -> Row:
    root = Path(__file__).resolve().parents[1]
    return {
        "protocol": sha256(PROTOCOL),
        "source": {
            p.relative_to(root).as_posix(): sha256(p)
            for p in root.rglob("*")
            if p.suffix in (".py", ".cpp")
        },
    }


def plan(spec: Row) -> Row:
    candidates, baseline = expand(spec)
    files = inputs(Path(spec["dataset"]), [25], spec.get("instances", []), split="tune")
    count = len(candidates)
    runs = 0
    seconds = 0.0
    for stage in spec["stages"]:
        n = len(files) * count * len(stage["seeds"])
        runs += n
        seconds += n * stage["budget_sec"]
        count = stage["keep"]
    return dict(
        baseline=baseline,
        configurations=len(candidates),
        runs=runs,
        seconds=seconds,
        dataset=sha256(Path(spec["dataset"])),
        maps={i.instance_id: sha256(p) for p, i in files},
        **fingerprint(),
    )


def checked(batch: Path, expected: Row) -> list[Row]:
    meta = read(batch / "run_meta.json")
    cfg = meta["config"]
    if (
        source_map(meta["source_sha256"]) != source_map(expected["source"])
        or meta["dataset_sha256"] != expected["dataset"]
        or not validate_batch_dir(batch).passed
    ):
        raise ValueError(f"Batch fingerprint or route audit failed: {batch}")
    rows = lines(batch / "runs.jsonl")
    ants = {s["variant"]: s["params"]["num_ants"] for s in cfg["solvers"]}
    validate_traces(rows, lines(batch / "traces.jsonl"), ants)
    for row in rows:
        if (
            row["algorithm"] != "aco"
            or row["stop_reason"] not in ("TIME_LIMIT", "ITER_LIMIT")
            or row["budget_sec"] != cfg["time_budget_sec_by_scale"][str(row["scale"])]
            or cfg["execution"]["stochastic_seeds"].index(row["seed"]) != row["repeat_idx"]
        ):
            raise ValueError("Run metadata mismatch")
    return rows


def batch_config(
    dataset: str,
    split: str,
    scales: list[int],
    maps: list[str],
    seeds: list[int],
    budgets: dict[int, float],
    variants: dict[str, Row],
    output: Path,
) -> Row:
    return dict(
        experiment_name=f"{split}_aco",
        dataset_config=portable_path(dataset),
        split=split,
        output_root=output.as_posix(),
        execution=dict(num_threads=1, stochastic_seeds=seeds),
        scales=scales,
        instances=maps,
        time_budget_sec_by_scale=budgets,
        solvers=[dict(algorithm="aco", variant=k, params=v) for k, v in variants.items()],
    )


def run_config(folder: Path, key: str, config: Row) -> Path:
    import yaml

    path = folder / "configs" / f"{key}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and yaml.safe_load(path.read_text(encoding="utf-8")) != config:
        raise ValueError("Batch configuration changed")
    if not path.exists():
        path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return run_experiment_batch(path)


def study(root: Path, spec: Row, *, through: int = 3, replay: bool = False) -> Row:
    candidates, baseline = expand(spec)
    info = plan(spec)
    for key, value in (("study_config", spec), ("candidates", candidates), ("plan", info)):
        save(root / f"{key}.json", value)
    maps = sorted(info["maps"])
    names = sorted(candidates)
    rng = Random(spec["execution"]["order_seed"])
    sel = spec["selection"]
    for number, stage in enumerate(spec["stages"], 1):
        folder = root / f"stage_{number}"
        seeds = stage["seeds"]
        order = maps.copy()
        rng.shuffle(order)
        rows = []
        for pos, m in enumerate(order, 1):
            shuffled = names.copy()
            rng.shuffle(shuffled)
            config = batch_config(
                spec["dataset"],
                "tune",
                [25],
                [m],
                seeds,
                {25: stage["budget_sec"]},
                {k: candidates[k] for k in shuffled},
                folder / "batches",
            )
            receipt = folder / "completed" / f"{m}.json"
            if receipt.exists():
                batch = folder / "batches" / read(receipt)["batch"]
            elif replay:
                raise ValueError(f"Incomplete stage {number}: {m}")
            else:
                print(f"Stage {number}: {pos}/{len(order)} {m}", flush=True)
                batch = run_config(folder, m, config)
            part = checked(batch, info)
            meta = read(batch / "run_meta.json")
            actual = meta["config"]
            for entry in actual["solvers"]:
                entry.pop("seeds")
            if batch_paths(actual) != json.loads(json.dumps(config)) or [
                item["sha256"] for item in meta["inputs"]
            ] != [info["maps"][m]]:
                raise ValueError("Batch input or parameter mismatch")
            cube(part, [m], names, seeds)
            save(
                receipt,
                dict(
                    batch=batch.name,
                    hashes={
                        f: sha256(batch / f)
                        for f in ("run_meta.json", "runs.jsonl", "traces.jsonl")
                    },
                ),
            )
            rows.extend(part)
        data = cube(rows, maps, names, seeds)
        ranking = rank(
            data,
            names,
            baseline,
            reps=sel["bootstrap_reps"] if number == 3 else 0,
            seed=sel["bootstrap_seed"],
        )
        save(folder / "ranking.json", ranking)
        if number == 3:
            result = select(ranking, baseline, sel["min_selection_frequency"])
            save(root / "summary" / "selection.json", result)
            save(root / "summary" / "selected_config.json", candidates[result["selected"]])
            return result
        names = promote(ranking, candidates, baseline, stage["keep"], number == 1)
        save(folder / "promoted.json", names)
        if through == number:
            return {"promoted": names}
    raise ValueError("Missing final stage")


def new_root() -> Path:
    return Path("results/tuning") / datetime.now().strftime("%Y%m%d_%H%M%S_%f_aco")


def batches(folder: Path) -> list[Path]:
    return [
        folder / "batches" / read(f)["batch"] for f in sorted((folder / "completed").glob("*.json"))
    ]


def freeze(root: Path, dest: Path | None = None) -> Path:
    """Replay a completed study and write a local draft, never the official lock."""
    if dest is None:
        dest = root / "aco_lock.draft.json"
    if dest.resolve() == LOCK.resolve():
        raise ValueError(f"Cannot write a study draft to the official lock: {LOCK}")
    spec = read(root / "study_config.json")
    protocol = read(PROTOCOL)
    sel = spec["selection"]
    if (
        spec["dataset"] != "data/dataset.yaml"
        or len(read(root / "candidates.json")) != 72
        or spec.get("instances")
        or spec["stages"] != read(SEARCH)["stages"]
        or spec["execution"]["order_seed"] != protocol["seeds"]["order"]
        or len(read(root / "plan.json")["maps"]) != 50
        or spec["stages"][-1]["seeds"] != protocol["seeds"]["tune"]
        or spec["stages"][-1]["budget_sec"] != protocol["budget_sec"]["25"]
        or sel["bootstrap_seed"] != protocol["seeds"]["bootstrap_tune"]
        or sel["bootstrap_reps"] != protocol["bootstrap_reps"]
        or sel["min_selection_frequency"] != protocol["stable_fraction"]
    ):
        raise ValueError("Only complete protocol-compliant studies can be frozen")
    decision = study(root, spec, replay=True)
    info = read(root / "plan.json")
    final = batches(root / "stage_3")
    save(
        dest,
        dict(
            study=root.as_posix(),
            study_hash=sha256(root / "study_config.json"),
            version=protocol["version"],
            solver_hashes=solver_hashes(),
            dataset=info["dataset"],
            **fingerprint(),
            git_commit=read(final[0] / "run_meta.json")["git_commit"],
            batches=[b.name for b in final],
            decision=decision,
            baseline=asdict(ACOConfig()),
            params=read(root / "summary" / "selected_config.json"),
            ranking=read(root / "stage_3" / "ranking.json"),
            seeds=protocol["seeds"]["test"],
            budgets=protocol["budget_sec"],
        ),
    )
    return dest


def _matches_solver_hashes(frozen: dict[str, str]) -> bool:
    current = solver_hashes()
    if current == frozen:
        return True
    # Allow only the reviewed solver with an explicit stop-decision time. The
    # original study keeps its own bytes, solver fingerprints and timing rules.
    # main@7dcf27b also added RESOURCE_LIMIT and a standalone route auditor.
    if (
        frozen.get("core/schema.py")
        != "eaa21fcae850d48f5ab8185b44dbd0645a287d3d27556d7a790682197878eb34"
        or frozen.get("solvers/aco/aco_solver.py")
        != "4f0ed62e243867abc3e0b195b1a8bb31b94c352b1aacf357e368f1fdae5e2d51"
        or "core/route_audit.py" in frozen
    ):
        return False
    deadline_fix = "7b2bdcd0e63cf04ff300f08ad99df9dc09dcd2b9804dca27ded2aa7504e6b340"
    return current == {
        **frozen,
        "solvers/aco/aco_solver.py": deadline_fix,
        "core/schema.py": "5422626ed8cc829de50ecd85df88cec6c6a7057d7f8f77eca939692dd9593a47",
        "core/route_audit.py": "f4916d1fe5566d0e18755997d8ee62dab4cbb08f2e8481d59f9b5b83568471a6",
    }


def locked(path: Path) -> Row:
    """The benchmark accepts only the independently published selection."""
    return validate_parameters(json.loads(official_lock(path)))


def validate_parameters(lock: Row) -> Row:
    """Internal consistency check for draft/legacy studies, not publication approval."""
    protocol = read(PROTOCOL)
    if (
        not _matches_solver_hashes(lock["solver_hashes"])
        or lock["protocol"] != sha256(PROTOCOL)
        or lock["dataset"] != sha256(Path("data/dataset.yaml"))
        or lock["baseline"] != asdict(ACOConfig())
        or lock["seeds"] != protocol["seeds"]["test"]
        or lock["budgets"] != protocol["budget_sec"]
        or name(ACOConfig(**lock["params"])) != lock["decision"]["selected"]
        or lock["decision"]
        != select(lock["ranking"], name(ACOConfig()), protocol["stable_fraction"])
        or any(
            lock["params"][k] != v
            for k, v in lock["baseline"].items()
            if k not in {"strategy", "alpha", "beta", "gamma", "evaporation_rate"}
        )
    ):
        raise ValueError("Frozen ACO study does not match current sources or protocol")
    return dict(lock)


def verify(path: Path) -> Path:
    lock = locked(path)
    budgets = {int(k): v for k, v in lock["budgets"].items()}
    variants = {name(ACOConfig()): lock["baseline"], lock["decision"]["selected"]: lock["params"]}
    folder = Path("results") / new_root().name
    config = batch_config(
        "data/dataset.yaml",
        "test",
        list(budgets),
        [],
        lock["seeds"],
        budgets,
        variants,
        folder / "batches",
    )
    maps = inputs(Path("data/dataset.yaml"), list(budgets), [], split="test")
    if any(sum(i.scale == n for _, i in maps) != 20 for n in budgets):
        raise ValueError("Expected 20 test instances per scale")
    batch = run_config(folder, "verification", config)
    rows = checked(batch, fingerprint())
    cube(rows, [i.instance_id for _, i in maps], list(variants), lock["seeds"])
    save(folder / "lock.json", lock)
    return batch
