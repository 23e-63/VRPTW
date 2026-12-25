"""Fixed release anchors for the R1G3 study. Never generated at load time."""

import json
from hashlib import sha256
from pathlib import Path

from vrptw.core.data_loader import sha256 as file_hash

TUNING = Path("results/published/tuning/aco")
VALIDATION = Path("results/published/aco")
ABLATION = Path("results/published/ablations/aco")
# Byte digests of independent, reviewed release inventories. Changing a local
# lock, ranking and/or manifest cannot make a replacement candidate official.
RELEASE = {
    TUNING: "d92a2fa3b8a1614ec2835f53faea41332d2456c7ce6ed4c6003de08bdf90e7cf",
    VALIDATION: "3b2bf0f25449224190b99416dcdf18a4295dda1e312e6555850cf5ceb92d552e",
    ABLATION: "c953b8b04494041afa5cd0297cb214ea4e9c5e0a963d7c3dc01f2d0f0941299d",
}


def check_release(root: Path) -> None:
    inventory = (root / "manifest.json").read_bytes()
    if sha256(inventory).hexdigest() != RELEASE[root]:
        raise ValueError(f"Frozen ACO manifest mismatch: {root}")
    files = json.loads(inventory)["files"]
    for name, expected in files.items():
        path = root / name
        if not path.is_file() or file_hash(path) != expected:
            raise ValueError(f"Frozen ACO evidence mismatch: {path}")


def official_lock(path: Path) -> bytes:
    check_release(TUNING)
    original = (TUNING / "aco_lock.json").read_bytes()
    # The Git worktree uses LF. Original receipts and study_hash cover CRLF bytes.
    data = path.read_bytes()
    if data not in (original, original.replace(b"\r\n", b"\n")):
        raise ValueError(f"Frozen ACO lock differs from accepted study: {path}")
    lock = json.loads(original)
    if file_hash(TUNING / "study_config.json") != lock["study_hash"]:
        raise ValueError("Frozen study configuration mismatch")
    return original
