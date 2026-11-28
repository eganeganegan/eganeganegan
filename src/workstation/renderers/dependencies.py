from itertools import combinations

import networkx as nx

from ..config import project
from ..source import canonical
from .svg import Panel, shorten

STYLES = {"declared": "", "shared": "6 4", "domain": "2 4", "import": "8 3 2 3"}


def relationships(repos, config):
    graph = nx.Graph()
    settings = config["dependencies"]
    login = config["profile"]["login"].casefold()
    for a, b in combinations(sorted(repos, key=lambda repo: repo.name.casefold()), 2):
        edges = {}
        directed = [
            f"{left.name} → {right.name}"
            for left, right in [(a, b), (b, a)]
            if f"{login}/{right.name.casefold()}" in left.repository_dependencies
        ]
        shared = sorted(set(a.dependencies) & set(b.dependencies))
        group_a = project(config, a.name).get("category")
        group_b = project(config, b.name).get("category")
        imported = [
            f"{left.name} → {right.name}"
            for left, right in [(a, b), (b, a)]
            if canonical(right.name.removesuffix(".jl")) in left.imports
        ]
        if directed:
            edges["declared"] = ", ".join(directed)
        if len(shared) >= settings["minimum_shared"]:
            edges["shared"] = ", ".join(shared)
        if settings["include_domains"] and group_a and group_a == group_b:
            edges["domain"] = group_a
        if imported and not directed:
            edges["import"] = ", ".join(imported)
        if edges:
            graph.add_edge(
                a.name,
                b.name,
                evidence=edges,
                weight=sum(1 if kind == "domain" else 2 for kind in edges),
            )
    return graph


def render(theme, graph, settings):
    if graph.number_of_edges() < settings["minimum_edges"] or not any(
        set(data["evidence"]) - {"domain"} for _, _, data in graph.edges(data=True)
    ):
        return None
    positions = nx.spring_layout(graph, seed=617, iterations=120)
    colors = dict(zip(STYLES, theme.accents, strict=True))
    panel = Panel(
        theme,
        "PROJECT RELATIONSHIPS",
        "Manifest declarations, shared third-party packages, matching import names "
        "and curated research domains.",
        310,
        right=f"{len(graph)} REPOSITORIES",
    )
    coords = {
        node: (380 + point[0] * 258, 145 + point[1] * 87) for node, point in positions.items()
    }
    for left, right, data in graph.edges(data=True):
        x1, y1 = coords[left]
        x2, y2 = coords[right]
        for i, (kind, evidence) in enumerate(data["evidence"].items()):
            offset = i * 4
            edge = panel.line(
                x1,
                y1 + offset,
                x2,
                y2 + offset,
                colors[kind],
                stroke_dasharray=STYLES[kind] or "none",
            )
            from xml.etree.ElementTree import SubElement

            SubElement(edge, "title").text = f"{kind}: {evidence}"
    for node, (x, y) in coords.items():
        panel.circle(x, y, 4, theme.green, stroke=theme.bg)
        panel.text(
            x,
            y + 17,
            shorten(node, 28),
            anchor="middle",
            size=10,
            paint_order="stroke",
            stroke=theme.panel,
            stroke_width=3,
        )
    for i, (kind, label) in enumerate(
        zip(
            STYLES,
            (
                "Declared repo URL",
                "Shared packages",
                "Shared domain",
                "Import name match",
            ),
            strict=True,
        )
    ):
        x = 16 + i * 185
        panel.line(x, 285, x + 23, 285, colors[kind], stroke_dasharray=STYLES[kind] or "none")
        panel.text(x + 30, 288, label, size=9)
    return panel.bytes()
