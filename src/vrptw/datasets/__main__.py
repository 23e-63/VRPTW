"""Execute from the project root. No formal sampling occurs on import."""

import argparse
from pathlib import Path

from .freeze import DATA, build, register, release, verify, verify_sealed
from .sources import fetch


def main():
    p = argparse.ArgumentParser(description=__doc__)
    action = p.add_subparsers(dest="action", required=True)
    acquire = action.add_parser("fetch")
    acquire.add_argument("--cache", type=Path, help="Verified SINTEF filenames for offline replay")
    methods = {
        "register": register,
        "build": build,
        "verify-sealed": verify_sealed,
        "release": release,
        "verify": verify,
    }
    for name in methods:
        action.add_parser(name)
    args = p.parse_args()
    if args.action == "fetch":
        fetch(DATA, args.cache)
    else:
        methods[args.action]()


if __name__ == "__main__":
    main()
