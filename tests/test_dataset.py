"""Data checks use no benchmark solver and do not expose sealed customer inputs."""

import csv
import hashlib
import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from vrptw.core.data_loader import entries, load_raw_instance, prepare_dataset, sha256, xml_bytes
from vrptw.core.schema import QuantizationSpec
from vrptw.datasets.freeze import DATA, replay, verify_hashes
from vrptw.datasets.generate import derive, generate, protocol
from vrptw.datasets.quality import edf_delta, no_overlap, validate_instance
from vrptw.datasets.sources import STANDARD, read_standard
from vrptw.experiment.runner import inputs, run_experiment_batch

LOCKED = "c14155cdfb0676255a12940497bb3820200cc1e8bf1dfbfb018d8c5876e25569"


def test_release_identity_counts_and_replay(dataset_config_path, tmp_path):
    assert sha256(DATA / "SHA256SUMS") == LOCKED
    sealed = (DATA / "sealed/test.aesgcm").exists() and not (DATA / "seeds/test.json").exists()
    verify_hashes(DATA, sealed)
    assert replay(DATA, public_only=sealed) == (64 if sealed else 144)
    grid = entries(dataset_config_path)
    assert Counter((r["split"], r["scale"]) for r in grid) == {
        ("tune", 25): 50,
        ("test", 10): 20,
        ("test", 25): 20,
        ("test", 50): 20,
        ("test", 100): 20,
        ("standard", 100): 14,
    }
    assert len({r["instance_id"] for r in grid}) == 144
    for field in ("map_sha256", "streams_sha256"):
        assert len({r[field] for r in grid if r["split"] != "standard"}) == 130
    assert all(r["attempt"] == 1 for r in grid if r["split"] != "standard")
    assert [r["instance_id"] for r in grid if r["split"] == "standard"] == STANDARD
    for part, count in (("tune", 50), ("standard", 14), ("test", 80)):
        if sealed and part == "test":
            with pytest.raises(FileNotFoundError):
                inputs(dataset_config_path, [10], [], split=part)
            continue
        files = prepare_dataset(dataset_config_path, tmp_path, split=part)
        assert len(files) == count
        for file in files:
            stored = DATA / "processed" / file.relative_to(tmp_path)
            assert file.read_bytes() == stored.read_bytes()


def test_reference_status():
    original, refs = read_standard(DATA)
    with (DATA / "reference/upper_bounds.csv").open() as f:
        bounds = list(csv.DictReader(f))
    assert len(bounds) == 14 == len(refs)
    assert all(r["proof"] == "False" for r in bounds)
    for name, x in original.items():
        assert x.scale == 100 and x.vehicle_capacity == (200 if name.startswith("R1") else 1000)
        assert refs[name]["proof"] is False
    assert refs["R101"]["integer_upper_bound"] == 1638
    assert refs["R101"]["original_distance"] == "1650.80"


def test_rng_reproducible_across_order_and_separated():
    base = read_standard(DATA)[0]["R101"]
    a, b = bytes(32), b"b" * 32
    key = "EXPLORATION"
    seeds = derive(a, key)
    assert (
        len(set(seeds.values()) | set(derive(b, key).values()) | set(derive(a, key + "2").values()))
        == 9
    )
    for stream, seed in seeds.items():
        assert seed == hashlib.sha256(f"{a.hex()}|{key}|{stream}".encode("ascii")).hexdigest()
    first = generate(base, key, 100, seeds)
    generate(base, key, 10, derive(b, key))
    assert first == generate(base, key, 100, seeds)
    assert first.vehicle_capacity == 100 and first.max_vehicles == 25
    assert len({(c.x, c.y) for c in first.nodes}) == 101
    for c in first.nodes[1:]:
        d = first.distance_matrix_int[0][c.index]
        assert d <= c.ready_time_int <= 160 - d and c.due_date_int - c.ready_time_int == 60


def test_corrupt_inputs_are_rejected(regression_data, tmp_path):
    x = entries(regression_data, "test", [10])[0]
    xml = x["xml"]
    good = xml.read_bytes()
    xml.write_bytes(good + b" ")
    with pytest.raises(ValueError, match="Checksum"):
        prepare_dataset(regression_data, tmp_path / "test-output")
    xml.write_bytes(good.replace(b'node id="1"', b'node id="0"', 1))
    with pytest.raises(ValueError):
        load_raw_instance(xml, QuantizationSpec())
    xml.write_bytes(good)
    x["processed"].write_text("{}")
    with pytest.raises(ValueError, match="Checksum"):
        inputs(regression_data, [10], [], split="test")
    with pytest.raises(ValueError, match="overwrite"):
        prepare_dataset(regression_data)
    manifest = regression_data.parent / "manifests/test-010.yaml"
    manifest.write_bytes(manifest.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="Manifest checksum"):
        entries(regression_data)


def test_quality_rejects_duplicate_subset_and_invalid_values(grouped):
    base = read_standard(DATA)[0]["R101"]
    demand = {c.demand for c in base.nodes[1:]}
    x = generate(base, "DEV", 10, derive(bytes(32), "DEV"))
    with pytest.raises(ValueError, match="Duplicate"):
        no_overlap({"a": x, "b": x})
    with pytest.raises(ValueError, match="nested"):
        no_overlap({"a": x, "b": replace(x, nodes=x.nodes[:4])})
    c = x.nodes[1]
    with pytest.raises(ValueError, match="coordinates"):
        xml_bytes(replace(x, nodes=(x.depot, replace(c, x=1.25), *x.nodes[2:])), "DEV")
    for change in (
        dict(demand=0),
        dict(service_time_int=9),
        dict(due_date_int=c.due_date_int - 1),
        dict(index=2),
        dict(x=0),
    ):
        bad = replace(x, nodes=(x.depot, replace(c, **change), *x.nodes[2:]))
        with pytest.raises(ValueError):
            validate_instance(bad, "test", 10, demand)
    matrix = [list(row) for row in x.distance_matrix_int]
    matrix[1][2] += 1
    with pytest.raises(ValueError, match="Arc"):
        validate_instance(
            replace(x, distance_matrix_int=tuple(map(tuple, matrix))), "test", 10, demand
        )
    assert edf_delta([1, 1, 2, 3], [1, 2, 3, 3]) == 0.25
    assert edf_delta([1, 1, 2], [2, 1, 1]) == 0


def test_split_gates(dataset_config_path, tmp_path):
    assert len(inputs(dataset_config_path, [25], [], split="tune")) == 50
    assert len(inputs(dataset_config_path, [100], [], split="standard")) == 14
    with pytest.raises(ValueError):
        inputs(dataset_config_path, [25], ["R101"], split="tune")
    with pytest.raises(ValueError):
        inputs(dataset_config_path, [25, 10], [], split="tune")
    with pytest.raises(ValueError):
        entries(dataset_config_path, "bogus")
    for name in ("heuristic", "aco", "lns"):
        cfg = yaml.safe_load((Path("configs/tuning") / f"{name}.yaml").read_text())
        assert cfg["split"] == "tune" and cfg["scales"] == [25] and not cfg["instances"]
        cfg["split"] = "test"
        bad = tmp_path / "bad.yaml"
        bad.write_text(yaml.safe_dump(cfg))
        with pytest.raises(ValueError, match="Tuning"):
            run_experiment_batch(bad)


def test_lock_detects_parameter_drift(tmp_path):
    p = Path("configs/protocol.json")
    spec = protocol(p)
    spec["model"]["capacity"] = 200
    bad = tmp_path / "protocol.json"
    bad.write_text(json.dumps(spec))
    with pytest.raises(ValueError, match="model"):
        protocol(bad)


def test_fixing_midpoints_would_falsely_reject_r101():
    """A matching upper bound on links can disprove fixed times, not flexible windows."""
    original, refs = read_standard(DATA)
    x = original["R101"]
    customers = x.nodes[1:]
    d = x.distance_matrix_int
    centers = {c.index: c.ready_time_int + c.due_date_int for c in customers}
    arcs = {
        c.index: [
            j
            for j, t in centers.items()
            if centers[c.index] + 2 * (c.service_time_int + d[c.index][j]) <= t
        ]
        for c in customers
    }
    # Strictly positive service makes all links advance time. Every interior
    # link of any fixed-time path cover must belong to a bipartite matching.
    mates = {}

    def augment(i, seen):
        for j in arcs[i]:
            if j in seen:
                continue
            seen.add(j)
            if j not in mates or augment(mates[j], seen):
                mates[j] = i
                return True
        return False

    links = sum(augment(i, set()) for i in arcs)
    assert links == 73
    assert len(customers) - links == 27 > x.max_vehicles
    assert len(refs["R101"]["routes"]) == 19 <= x.max_vehicles
