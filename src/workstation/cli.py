import argparse
import logging
import re
from datetime import date, datetime, timezone
from pathlib import Path

from .cache import Unavailable
from .config import load
from .pipeline import run


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate the scientific workstation profile.")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, help="Write a preview into a separate directory.")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument(
        "--require-live",
        action="store_true",
        help="Exit if the GitHub repository listing cannot be collected.",
    )
    parser.add_argument("--snapshot", type=Path, help="Use a recorded public snapshot.")
    parser.add_argument("--pdb", type=str.upper, help="Override the daily RCSB PDB entry.")
    parser.add_argument(
        "--date",
        type=date.fromisoformat,
        default=datetime.now(timezone.utc).date(),
        help="Override the UTC collection date for reproducible replay.",
    )
    parser.add_argument("--tree", choices=("rectangular", "radial"))
    args = parser.parse_args(argv)
    if args.pdb and not re.fullmatch(r"[0-9][A-Z0-9]{3}", args.pdb):
        parser.error("--pdb requires a valid four-character PDB ID")
    if args.require_live and (args.offline or args.snapshot):
        parser.error("--require-live cannot be combined with --offline or --snapshot")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    root = args.root.resolve()
    try:
        files = run(
            root,
            (args.output or root).resolve(),
            load(root / "config.toml"),
            args.date,
            offline=args.offline,
            require_live=args.require_live,
            snapshot_path=args.snapshot,
            structure_id=args.pdb,
            style=args.tree,
        )
    except (OSError, ValueError, Unavailable) as exc:
        parser.exit(1, f"workstation: {exc}\n")
    logging.info("Rendered %d files", len(files))


if __name__ == "__main__":
    main()
