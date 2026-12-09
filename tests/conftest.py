"""公共测试夹具（供各模块单元测试与端到端冒烟测试共享）。"""

from __future__ import annotations

from pathlib import Path

import pytest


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
