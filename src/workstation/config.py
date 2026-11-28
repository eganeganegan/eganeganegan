import re
import tomllib
from pathlib import Path


def load(path: Path):
    with path.open("rb") as stream:
        config = tomllib.load(stream)
    profile = config["profile"]
    molecule = config["molecule"]
    identifiers = molecule["entries"] + [molecule["fallback"]]
    if not molecule["entries"] or any(
        not re.fullmatch(r"[0-9][A-Z0-9]{3}", x) for x in identifiers
    ):
        raise ValueError("Configure at least one valid four-character PDB ID")
    if not 1 <= profile["contribution_days"] <= 366:
        raise ValueError("contribution_days must be between 1 and 366")
    if profile["tree_style"] not in {"radial", "rectangular"}:
        raise ValueError("tree_style must be radial or rectangular")
    if molecule["representation"] not in {"atoms", "backbone"} or molecule["max_points"] < 2:
        raise ValueError("Configure atoms or backbone and a point budget of at least 2")
    if config["ascii"]["backend"] not in {"auto", "standalone", "proteintty"}:
        raise ValueError("Unknown ASCII backend")
    if not 12 <= config["ascii"]["width"] <= 106 or not 6 <= config["ascii"]["height"] <= 36:
        raise ValueError("ASCII dimensions must be within 12–106 columns and 6–36 rows")
    return config


def project(config, name):
    return next(
        (
            entry
            for key, entry in config.get("projects", {}).items()
            if entry.get("name", key).casefold() == name.casefold()
        ),
        {},
    )


def ordered_repositories(config, repos):
    featured = {name.casefold(): index for index, name in enumerate(config["profile"]["featured"])}
    return sorted(
        repos,
        key=lambda repo: (featured.get(repo.name.casefold(), len(featured)), repo.name.casefold()),
    )
