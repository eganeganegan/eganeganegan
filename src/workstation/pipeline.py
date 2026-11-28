import json
from collections import Counter
from dataclasses import asdict
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from . import github, pdb
from .cache import Http, Unavailable, atomic_write, token_from_env
from .config import ordered_repositories, project
from .models import Snapshot
from .renderers import (
    activity,
    ascii_protein,
    benchmarks,
    dependencies,
    header,
    language,
    molecule,
    process_monitor,
    repository_tree,
)
from .research import literature
from .themes import THEMES


def save_snapshot(path, snapshot):
    atomic_write(
        path,
        (
            json.dumps(asdict(snapshot), ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        ).encode(),
    )


def collect(http, config, today):
    profile = config["profile"]
    login = profile["login"]
    workflows = {
        value.get("name", key).casefold(): value["ci_workflow"]
        for key, value in config.get("projects", {}).items()
        if "ci_workflow" in value
    }
    repos = github.repositories(http, login, today, profile["archive_max_mb"], workflows)
    calendar = github.optional(
        "Contribution calendar",
        lambda: github.contributions(http, login, today, profile["contribution_days"]),
    )
    papers = (
        literature(http, config["literature"], today) if config["literature"]["enabled"] else []
    )
    return Snapshot(today.isoformat(), repos, calendar, papers)


def markdown(value):
    if value is None or value == "":
        return "Unavailable"
    text = " ".join(str(value).split())
    return "".join(f"&#{ord(char)};" if char in "<>&|[]()_*!~`" else char for char in text)


def safe_url(value):
    parsed = urlsplit(value or "")
    if parsed.scheme != "https" or not parsed.netloc or parsed.username:
        return "#"
    return value.replace("<", "%3C").replace(">", "%3E").replace(" ", "%20")


def primary_language(repo):
    if repo.language:
        return repo.language
    counts = {name: stats.get("code", 0) for name, stats in (repo.source or {}).items()}
    dominant = max(counts, key=lambda key: (counts[key], key), default=None)
    return f"{dominant} (scanned)" if dominant and counts[dominant] else None


def repo_totals(repo):
    counts = Counter()
    for metrics in (repo.source or {}).values():
        counts.update(metrics)
    return counts


def render(root, output, config, snapshot, structure, style=None):
    profile = config["profile"]
    repos = ordered_repositories(config, snapshot.repositories)
    today = date.fromisoformat(snapshot.date)
    png_enabled = config["molecule"]["export_png"]
    benchmark_sets = list(benchmarks.load(root / "data" / "benchmarks").items())
    graph = dependencies.relationships(repos, config)
    ascii_frame = (
        ascii_protein.frame(structure, config["ascii"], config["molecule"]["camera"])
        if structure
        else None
    )
    files = {}
    labels = {
        "header": f"Scientific computing workstation for {profile['name']}",
        "molecule": f"Orthographic view of RCSB structure {structure.identifier}"
        if structure
        else "",
        "terminal": "Terminal molecular snapshot from deposited coordinates",
        "similarity": "Repository similarity dendrogram based on public repository features",
        "monitor": "Public repository activity and workflow status",
        "contributions": (
            f"GitHub contribution heatmap. {sum(snapshot.contributions.values()):,} contributions"
            if snapshot.contributions
            else ""
        ),
        "commits": "Thirty-day commit frequency for displayed public repositories",
        "source": "Source lines, comments, blank lines, and files by language",
        "dependencies": "Graph of repository dependencies and other project relationships",
    }
    visible = set()

    def add(theme_name, asset, data, extension="svg"):
        if data is not None:
            files[Path("assets") / theme_name / f"{asset}.{extension}"] = data
            if extension == "svg":
                visible.add(asset)

    for name, theme in THEMES.items():
        add(name, "header", header.render(theme, profile, structure, config["molecule"]))
        if structure:
            add(name, "molecule", molecule.render(theme, structure, config["molecule"]))
            add(
                name,
                "terminal",
                ascii_protein.render(theme, structure, config["ascii"], ascii_frame),
            )
            if png_enabled:
                add(name, "molecule", molecule.png(theme, structure, config["molecule"]), "png")
        add(name, "similarity", repository_tree.render(theme, repos, config, style))
        add(name, "monitor", process_monitor.render(theme, repos, today, profile["monitor_limit"]))
        add(
            name,
            "contributions",
            activity.render(theme, snapshot.contributions, profile["contribution_summaries"]),
        )
        add(
            name,
            "commits",
            activity.render_commits(theme, repos[: profile["monitor_limit"]], today),
        )
        add(name, "source", language.render(theme, repos))
        add(name, "dependencies", dependencies.render(theme, graph, config["dependencies"]))
        for index, (key, rows) in enumerate(benchmark_sets, 1):
            asset = f"benchmark-{index:02d}"
            labels[asset] = f"{key[0]} {key[1]} benchmark measurements"
            add(name, asset, benchmarks.render(theme, key, rows))

    groups = {}
    for repo in repos:
        entry = project(config, repo.name)
        groups.setdefault(entry.get("group", "Other public software"), []).append((repo, entry))

    environment = Environment(
        loader=FileSystemLoader(root / "templates"),
        autoescape=False,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    environment.filters.update(md=markdown, url=safe_url, primary=primary_language)
    template = environment.get_template("README.md.j2")
    readme = template.render(
        profile=profile,
        groups=groups,
        structure=structure,
        visible=visible,
        labels=labels,
        snapshot=snapshot,
        monthly=activity.monthly(snapshot.contributions or {}),
        scan_totals=[(repo, repo_totals(repo)) for repo in repos if repo.source is not None],
        monitored=[
            (repo, process_monitor.frequencies(repo, today))
            for repo in repos[: profile["monitor_limit"]]
        ],
        benchmark_sets=benchmark_sets,
        png_enabled=png_enabled,
        edges=[(a, b, evidence["evidence"]) for a, b, evidence in graph.edges(data=True)],
        ascii_attribution=ascii_frame[1] if ascii_frame else None,
        tree_style=style or profile["tree_style"],
        show_literature=config["literature"]["enabled"],
    )
    files[Path("README.md")] = readme.encode()
    for path, data in files.items():
        final = output / path
        if not final.exists() or final.read_bytes() != data:
            atomic_write(final, data)
    managed = {
        "header",
        "molecule",
        "terminal",
        "similarity",
        "monitor",
        "contributions",
        "commits",
        "source",
        "dependencies",
    }
    for theme in THEMES:
        for path in (output / "assets" / theme).glob("*"):
            if (path.stem in managed or path.stem.startswith("benchmark-")) and (
                path.suffix in {".svg", ".png"} and path.relative_to(output) not in files
            ):
                path.unlink()
    return files


def run(
    root,
    output,
    config,
    today,
    *,
    offline=False,
    require_live=False,
    snapshot_path=None,
    structure_id=None,
    style=None,
):
    http = Http(root / "data" / "cache", token=token_from_env(), offline=offline)
    bundled = root / "data" / "snapshots" / "bootstrap.json"
    recent = http.root / "latest.json"
    choice = snapshot_path
    if offline and choice is None:
        choice = recent if recent.exists() else bundled
    if choice:
        snapshot = Snapshot.from_dict(json.loads(choice.read_text()))
    else:
        try:
            snapshot = collect(http, config, today)
            # Save the exact public inputs for local offline rebuilds, outside version control.
            save_snapshot(recent, snapshot)
        except Unavailable as exc:
            if require_live:
                raise
            github.LOG.warning("Using a stored public snapshot (%s)", exc)
            fallback = recent if recent.exists() else bundled
            snapshot = Snapshot.from_dict(json.loads(fallback.read_text()))
    structure = pdb.select(
        http, root, config["molecule"], date.fromisoformat(snapshot.date), structure_id
    )
    if structure_id and structure is None:
        raise Unavailable(f"Could not load requested PDB entry {structure_id}")
    return render(root, output, config, snapshot, structure, style)
