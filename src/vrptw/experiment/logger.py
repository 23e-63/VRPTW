"""Immutable batch creation and JSON Lines output."""

import json
from pathlib import Path
from typing import Any


class BatchLogger:
    def __init__(self, batch_dir: str | Path) -> None:
        self.batch_dir = Path(batch_dir)
        self.batch_dir.mkdir(parents=True, exist_ok=False)
        self.run_meta_path = self.batch_dir / "run_meta.json"
        self.runs_path = self.batch_dir / "runs.jsonl"
        self.traces_path = self.batch_dir / "traces.jsonl"
        self.figures_dir = self.batch_dir / "figures"
        self.figures_dir.mkdir()
        self.runs_path.touch()
        self.traces_path.touch()
        self.last: dict[str, float] = {}

    def write_run_meta(self, meta_data: dict[str, Any]) -> None:
        with self.run_meta_path.open("x") as f:
            json.dump(meta_data, f, indent=2, allow_nan=False)

    def append_run(self, run_record: dict[str, Any]) -> None:
        with self.runs_path.open("a") as f:
            f.write(json.dumps(run_record, allow_nan=False) + "\n")

    def append_trace(self, trace_record: dict[str, Any]) -> None:
        key = trace_record["run_id"]
        t = trace_record["elapsed_sec"]
        if t < self.last.get(key, 0):
            raise ValueError("Nonmonotonic trace")
        self.last[key] = t
        with self.traces_path.open("a") as f:
            f.write(json.dumps(trace_record, allow_nan=False) + "\n")
