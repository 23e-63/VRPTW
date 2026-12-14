"""公共测试夹具（供各模块单元测试与端到端冒烟测试共享）。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("MPLBACKEND", "Agg")


@pytest.fixture(scope="session")
def repo_root() -> Path:
    """项目根目录路径。"""
    return Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def fixtures_dir(repo_root: Path) -> Path:
    """手算边界测试夹具目录。"""
    return repo_root / "tests" / "fixtures"


@pytest.fixture(scope="session")
def dataset_config_path(repo_root: Path) -> Path:
    """数据集定义清单 data/dataset.yaml 路径。"""
    return repo_root / "data" / "dataset.yaml"


@pytest.fixture
def grouped():
    """Independent hand-solvable regression inputs, not part of any experiment.

    Four simultaneous customers at each location. Travel to another site exceeds
    the entire window, and one vehicle can serve all customers at its site.
    """
    from vrptw.core.distance import compute_distance_matrix_int
    from vrptw.core.schema import Customer, Instance, QuantizationSpec

    def make(n):
        nodes = (
            Customer(0, 0, 0, 0, 0, 0, 2500, 0),
            *(
                Customer(i, i, 40 * ((i - 1) // 4 + 1), 0, 25, 1100, 1130, 10)
                for i in range(1, n + 1)
            ),
        )
        spec = QuantizationSpec()
        return Instance(
            f"SYNTH{n}", n, (n + 3) // 4, 100, spec, nodes, compute_distance_matrix_int(nodes, spec)
        )

    return make


@pytest.fixture
def regression_data(tmp_path, grouped):
    """A fixture data root for batch tests. No production solves in unit tests."""
    from dataclasses import asdict, replace

    import yaml

    from vrptw.core.data_loader import save_processed_instance, sha256, xml_bytes

    root = tmp_path / "data"
    parts = []
    (root / "manifests").mkdir(parents=True)
    for n in (10, 25, 50, 100):
        x = grouped(n)
        xml = root / "xml" / "test" / f"n{n}" / f"{x.instance_id}_{n:03}.xml"
        xml.parent.mkdir(parents=True)
        xml.write_bytes(xml_bytes(x, "fixture"))
        processed = root / "processed" / "test" / f"n{n}" / f"{x.instance_id}.json"
        save_processed_instance(replace(x, source_sha256=sha256(xml)), processed)
        manifest = root / "manifests" / f"test-{n:03}.yaml"
        manifest.write_text(
            yaml.safe_dump(
                [
                    dict(
                        instance_id=x.instance_id,
                        xml_sha256=sha256(xml),
                        json_sha256=sha256(processed),
                    )
                ]
            )
        )
        parts.append(dict(split="test", scale=n, count=1, sha256=sha256(manifest)))
    cfg = root / "dataset.yaml"
    cfg.write_text(yaml.safe_dump(dict(quantization=asdict(x.quantization), partitions=parts)))
    return cfg
