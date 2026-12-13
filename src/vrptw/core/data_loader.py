"""Read VRP-REP XML and materialize hash-checked, reproducible project inputs."""

from __future__ import annotations

import hashlib
import json
import xml.etree.ElementTree as ET
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from vrptw.core.distance import compute_distance_matrix_int, quantize_value
from vrptw.core.schema import Customer, Instance, QuantizationSpec


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_dataset_config(dataset_config_path: str | Path) -> dict[str, Any]:
    config = yaml.safe_load(Path(dataset_config_path).read_text(encoding="utf-8"))
    if not isinstance(config, dict) or not config.get("raw_files") or not config.get("scales"):
        raise ValueError("Empty dataset")
    return config


def _integer(text: str | None) -> int:
    if text is None or Decimal(text) != int(Decimal(text)):
        raise ValueError(f"Expected integer, got {text}")
    return int(Decimal(text))


def load_raw_instance(
    raw_path: str | Path, quantization: QuantizationSpec, customer_ids: list[int] | None = None
) -> Instance:
    if not quantization.travel_time_equals_distance or quantization.scale_factor <= 0:
        raise ValueError("Unsupported travel time convention")
    path = Path(raw_path)
    root = ET.parse(path).getroot()
    fleet = root.find("fleet/vehicle_profile")
    if (
        fleet is None
        or fleet.findtext("departure_node") != "0"
        or fleet.findtext("arrival_node") != "0"
    ):
        raise ValueError("Expected a single depot with index 0")

    def time(value: str | None) -> int:
        if value is None:
            raise ValueError("Missing time")
        return quantize_value(float(value), quantization)

    points = {int(p.attrib["id"]): p for p in root.findall("network/nodes/node")}
    requests = root.findall("requests/request")
    orders = {int(r.attrib["node"]): r for r in requests}
    ids = sorted(orders) if customer_ids is None else customer_ids
    if not ids or 0 in ids or len(set(ids)) != len(ids) or len(orders) != len(requests):
        raise ValueError("Invalid customer set")
    nodes = []
    for i, key in enumerate([0, *ids]):
        point = points[key]
        if i:
            r = orders[key]
            demand = _integer(r.findtext("quantity"))
            ready = time(r.findtext("tw/start"))
            due = time(r.findtext("tw/end"))
            service = time(r.findtext("service_time"))
        else:
            demand = ready = service = 0
            due = time(fleet.findtext("max_travel_time"))
        if demand < 0 or due < ready:
            raise ValueError("Invalid demand or time window")
        nodes.append(
            Customer(
                i,
                key,
                float(point.findtext("cx") or ""),
                float(point.findtext("cy") or ""),
                demand,
                ready,
                due,
                service,
            )
        )
    return Instance(
        path.stem.split("_")[0],
        len(ids),
        int(fleet.attrib["number"]),
        _integer(fleet.findtext("capacity")),
        quantization,
        tuple(nodes),
        compute_distance_matrix_int(tuple(nodes), quantization),
        sha256(path),
    )


def save_processed_instance(instance: Instance, output_path: str | Path) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(asdict(instance), sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def load_processed_instance(processed_path: str | Path) -> Instance:
    data = json.loads(Path(processed_path).read_text())
    data["nodes"] = tuple(Customer(**x) for x in data["nodes"])
    data["distance_matrix_int"] = tuple(tuple(row) for row in data["distance_matrix_int"])
    data["quantization"] = QuantizationSpec(**data["quantization"])
    return Instance(**data)


def prepare_dataset(
    dataset_config_path: str | Path, output_root: str | Path | None = None
) -> list[Path]:
    config = load_dataset_config(dataset_config_path)
    repo = Path(dataset_config_path).resolve().parent.parent
    spec = QuantizationSpec(**config["quantization"])
    files = []
    for level in config["scales"]:
        n = level["size"]
        folder = Path(output_root) / f"n{n}" if output_root else repo / level["output_dir"]
        for row in config["raw_files"]:
            src = row["derived_n10_xml"] if n == 10 else row["scale_sources"][n]
            path = repo / src["path"]
            if sha256(path) != src["sha256"]:
                raise ValueError(f"Checksum mismatch {path}")
            inst = load_raw_instance(path, spec)
            if inst.scale != n or inst.instance_id != row["instance_id"]:
                raise ValueError(f"Instance mismatch {path}")
            dest = folder / f"{inst.instance_id}.json"
            save_processed_instance(inst, dest)
            files.append(dest)
    return files
