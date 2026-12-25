"""Export accepted batches only, from the original experiment workspace."""

import argparse
import json
import re
from pathlib import Path

from scripts.aco_batches import require
from scripts.repair_aco_timing import resolve
from vrptw.core.data_loader import sha256
from vrptw.experiment.aco_tuning import read

PRIVATE = re.compile(rb"(?i)(?:[a-z]:[\\/]|/(?:users|home)/|\\\\users\\\\)")
ROOT = Path("results/published")


def copy_file(src, dest, redactions):
    data = src.read_bytes()
    if dest.name == "environment.json" or dest.parent.name == "sessions":
        meta = read(src)
        if "executable" in meta:
            del meta["executable"]
            redactions[dest.name] = {"removed": ["executable"], "original_sha256": sha256(src)}
        data = (json.dumps(meta, indent=2, sort_keys=True) + "\n").encode()
    if dest.suffix not in {".png", ".pdf"}:
        data.decode("utf-8")
        require(not PRIVATE.search(data), f"private path in {src.name}")
    if dest.exists():
        require(dest.read_bytes() == data, f"refusing to overwrite {dest}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("xb") as stream:
        stream.write(data)


def publish(source, dest, count, extra):
    redactions = {}
    files = {
        p.relative_to(source): p
        for p in source.rglob("*")
        if p.is_file() and p.suffix in {".json", ".jsonl", ".csv", ".yaml", ".pdf", ".png"}
    }
    markers = sorted(source.rglob("completed/*.json"))
    require(len(markers) == count, source.name)
    accepted = {resolve(p.parent.parent, p.stem) for p in markers}
    require(len(accepted) == count, "duplicate batches")
    require(
        {p.parent for p in files.values() if p.name == "runs.jsonl"} == accepted, "unlisted batch"
    )
    for src in extra:
        files[src.relative_to(source.parent)] = src
    hashes = {}
    for rel, src in sorted(files.items(), key=lambda pair: pair[0].as_posix()):
        out = dest / rel
        copy_file(src, out, redactions)
        hashes[rel.as_posix()] = sha256(out)
    manifest = dict(batches=count, files=hashes, redactions=redactions)
    path = dest / "manifest.json"
    if path.exists():
        require(read(path) == manifest, path)
    else:
        path.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
        )
    print(dest, len(hashes), sha256(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=Path("results"),
        help="Local results directory containing tuning/ and evaluation/",
    )
    src = parser.parse_args().source
    tuning = src / "tuning/aco_r1g3_final"
    evaluation = src / "evaluation/aco_r1g3"
    for root, rel, key in [
        (tuning, "replacement_manifest.json", "sha256"),
        (evaluation, "audit.json", "hashes"),
    ]:
        for name, digest in read(root / "provenance" / rel)[key].items():
            require(sha256(root / name) == digest, name)
    require(
        read(tuning / "aco_lock.json")
        == read(evaluation / "aco_lock.json")
        == read(Path("configs/aco_lock.json")),
        "lock mismatch",
    )
    publish(tuning, ROOT / "tuning/aco", 150, [])
    publish(
        evaluation / "validation",
        ROOT / "aco",
        80,
        [
            evaluation / "experiment_plan.json",
            evaluation / "aco_lock.json",
            *(evaluation / "provenance").rglob("*.json"),
        ],
    )
    publish(evaluation / "ablation", ROOT / "ablations/aco", 80, [])


if __name__ == "__main__":
    main()
