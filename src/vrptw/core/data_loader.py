"""Read VRP-REP XML and materialize hash-checked, reproducible project inputs."""

from __future__ import annotations

import hashlib
import json
import re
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
    config = yaml.safe_load(Path(dataset_config_path).read_text())
    if not isinstance(config, dict) or not config.get("partitions"):
        raise ValueError("Empty dataset")
    if config.get("quantization") != asdict(QuantizationSpec()):
        raise ValueError("Wrong quantization policy")
    return config


def entries(
    dataset: str | Path, split: str | None = None, scales: list[int] | None = None
) -> list[dict[str, Any]]:
    """Only expand rows in the requested partition. Never form a size × ID product."""
    root = Path(dataset).resolve().parent
    cfg = load_dataset_config(dataset)
    rows = []
    seen = set()
    partitions = set()
    for part in cfg["partitions"]:
        name, n = part["split"], part["scale"]
        if (
            not re.fullmatch("[a-z]+", name)
            or type(n) is not int
            or n < 1
            or (name, n) in partitions
        ):
            raise ValueError("Invalid or duplicate partition")
        partitions.add((name, n))
        if split is not None and split != name or scales is not None and n not in scales:
            continue
        path = root / "manifests" / f"{name}-{n:03}.yaml"
        if sha256(path) != part["sha256"]:
            raise ValueError(f"Manifest checksum mismatch {path}")
        items = yaml.safe_load(path.read_text())
        if not items or len(items) != part["count"]:
            raise ValueError(f"Manifest size mismatch {path}")
        for r in items:
            key = r["instance_id"]
            if not re.fullmatch("[A-Z0-9]+", key) or key in seen:
                raise ValueError(f"Invalid or duplicate ID {key}")
            seen.add(key)
            rows.append(
                dict(
                    r,
                    split=name,
                    scale=n,
                    xml=root / "xml" / name / f"n{n}" / f"{key}_{n:03}.xml",
                    processed=root / "processed" / name / f"n{n}" / f"{key}.json",
                )
            )
    if not rows or (scales is not None and set(scales) != {r["scale"] for r in rows}):
        raise ValueError("Empty or unknown partition")
    return rows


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
        or len(root.findall("fleet/vehicle_profile")) != 1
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
    if (
        len(points) != len(root.findall("network/nodes/node"))
        or set(points) != {0, *orders}
        or any(i not in orders for i in ids)
        or any(r.attrib.get("id") != r.attrib["node"] for r in requests)
        or root.findtext("network/decimals") != "0"
    ):
        raise ValueError("Invalid XML node or request identity")
    if int(fleet.attrib["number"]) <= 0 or _integer(fleet.findtext("capacity")) <= 0:
        raise ValueError("Invalid fleet")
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


def processed_bytes(instance: Instance) -> bytes:
    # XML parses coordinates as floats even for integral points.
    doc = asdict(instance)
    for c in doc["nodes"]:
        c["x"], c["y"] = float(c["x"]), float(c["y"])
    return (json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def save_processed_instance(instance: Instance, output_path: str | Path) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(processed_bytes(instance))


def load_processed_instance(processed_path: str | Path) -> Instance:
    data = json.loads(Path(processed_path).read_text())
    data["nodes"] = tuple(Customer(**x) for x in data["nodes"])
    data["distance_matrix_int"] = tuple(tuple(row) for row in data["distance_matrix_int"])
    data["quantization"] = QuantizationSpec(**data["quantization"])
    return Instance(**data)


def prepare_dataset(
    dataset_config_path: str | Path,
    output_root: str | Path | None = None,
    *,
    split: str | None = None,
) -> list[Path]:
    """Recover processed JSON from XML, checking the frozen bytes before writing."""
    files = []
    for row in entries(dataset_config_path, split):
        path = row["xml"]
        if sha256(path) != row["xml_sha256"]:
            raise ValueError(f"Checksum mismatch {path}")
        inst = load_raw_instance(path, QuantizationSpec())
        if inst.scale != row["scale"] or inst.instance_id != row["instance_id"]:
            raise ValueError(f"Instance mismatch {path}")
        dest = row["processed"]
        if output_root is not None:
            dest = Path(output_root) / row["split"] / f"n{inst.scale}" / dest.name
        raw = processed_bytes(inst)
        if hashlib.sha256(raw).hexdigest() != row["json_sha256"]:
            raise ValueError(f"Conversion drift {dest}")
        if dest.exists() and dest.read_bytes() != raw:
            raise ValueError(f"Refusing to overwrite drifted input {dest}")
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw)
        files.append(dest)
    return files


def xml_bytes(x: Instance, dataset: str) -> bytes:
    if any(int(c.x) != c.x or int(c.y) != c.y for c in x.nodes):
        raise ValueError("The study requires integer coordinates")
    root = ET.Element("instance")
    info = ET.SubElement(root, "info")
    ET.SubElement(info, "dataset").text = dataset
    ET.SubElement(info, "name").text = f"{x.instance_id}_{x.scale:03d}"
    network = ET.SubElement(root, "network")
    nodes = ET.SubElement(network, "nodes")
    ET.SubElement(network, "euclidean")
    ET.SubElement(network, "decimals").text = "0"
    fleet = ET.SubElement(root, "fleet")
    profile = ET.SubElement(fleet, "vehicle_profile", type="0", number=str(x.max_vehicles))
    ET.SubElement(profile, "departure_node").text = "0"
    ET.SubElement(profile, "arrival_node").text = "0"
    ET.SubElement(profile, "capacity").text = str(x.vehicle_capacity)
    ET.SubElement(profile, "max_travel_time").text = str(x.depot.due_date_int)
    req = ET.SubElement(root, "requests")
    for c in x.nodes:
        key = str(c.index)
        p = ET.SubElement(nodes, "node", id=key, type=str(int(c.index > 0)))
        ET.SubElement(p, "cx").text = str(int(c.x))
        ET.SubElement(p, "cy").text = str(int(c.y))
        if c.index:
            r = ET.SubElement(req, "request", id=key, node=key)
            tw = ET.SubElement(r, "tw")
            ET.SubElement(tw, "start").text = str(c.ready_time_int)
            ET.SubElement(tw, "end").text = str(c.due_date_int)
            ET.SubElement(r, "quantity").text = str(c.demand)
            ET.SubElement(r, "service_time").text = str(c.service_time_int)
    ET.indent(root, space="    ")
    return bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True)) + b"\n"
