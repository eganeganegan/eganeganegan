import re
from collections import Counter
from itertools import combinations
from math import cos, pi, sin

import numpy as np
from scipy.cluster.hierarchy import leaves_list, linkage
from scipy.spatial.distance import squareform

from ..config import project
from .svg import Panel, shorten

TOKEN = re.compile(r"(?u)\b[\w-]{3,}\b")
STOP = set(
    """the and for our that with this from which are can has have its how then your
              use using docs documentation github https http org com readme markdown code
              version versions workflow workflows actions build badge badges license license-mit
              main available example examples running run command install requirements
              tests test releases release details see also into about should through more""".split()
)


def words(text):
    text = re.sub(r"https?://[^\s)\]]+|^\s*\[?!\[.*$", " ", text, flags=re.M)
    return [
        word for word in TOKEN.findall(text.casefold()) if word not in STOP and not word.isdigit()
    ]


def cosine(a, b):
    norm = np.linalg.norm(list(a.values())) * np.linalg.norm(list(b.values()))
    return float(sum(value * b.get(key, 0) for key, value in a.items()) / norm) if norm else None


def jaccard(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a or b else None


def language(a, b):
    if not a or not b:
        return None
    sum_a, sum_b = sum(a.values()), sum(b.values())
    if not sum_a or not sum_b:
        return None
    return sum(min(a.get(key, 0) / sum_a, b.get(key, 0) / sum_b) for key in a.keys() | b.keys())


def source_composition(repo):
    return {name: counts.get("code", 0) for name, counts in (repo.source or {}).items()}


def composition_similarity(a, b):
    if a.language_bytes and b.language_bytes:
        return language(a.language_bytes, b.language_bytes)
    return language(source_composition(a), source_composition(b))


def feature_matrices(repos):
    texts = [Counter(words(repo.description + " " + repo.readme)) for repo in repos]
    presence = Counter(word for counts in texts for word in counts)
    tfidf = [
        {
            word: (1 + np.log(count)) * (1 + np.log((1 + len(repos)) / (1 + presence[word])))
            for word, count in counts.items()
        }
        for counts in texts
    ]
    features = [
        Counter(
            {
                f"{group}:{token.casefold()}": 1
                for group, values in (
                    ("topic", repo.topics),
                    ("directory", repo.structure),
                    ("dependency", repo.dependencies),
                    ("language", repo.language_bytes or source_composition(repo)),
                )
                for token in values
            }
        )
        for repo in repos
    ]
    return tfidf, features


def distance_matrix(repos, weights):
    tfidf, features = feature_matrices(repos)
    matrix = np.zeros((len(repos), len(repos)))
    for i, j in combinations(range(len(repos)), 2):
        a, b = repos[i], repos[j]
        similarities = {
            "cosine": cosine(features[i], features[j]),
            "jaccard": jaccard(a.topics, b.topics),
            "language": composition_similarity(a, b),
            "tfidf": cosine(tfidf[i], tfidf[j]),
            "dependencies": jaccard(a.dependencies, b.dependencies),
        }
        scores = [
            (weights[key], value)
            for key, value in similarities.items()
            if value is not None and weights.get(key, 0) > 0
        ]
        total = sum(weight for weight, _ in scores)
        similarity = sum(weight * value for weight, value in scores) / total if total else 0
        matrix[i, j] = matrix[j, i] = np.clip(1 - similarity, 0, 1)
    return matrix


def dendrogram(repos, settings):
    matrix = distance_matrix(repos, settings)
    return linkage(squareform(matrix), method=settings["linkage"], optimal_ordering=True)


def render(theme, repos, config, style=None):
    repos = sorted(
        (
            repo
            for repo in repos
            if repo.readme
            or repo.structure
            or repo.language_bytes
            or repo.topics
            or repo.description
            or repo.dependencies
        ),
        key=lambda repo: repo.name.casefold(),
    )
    if len(repos) < 2:
        return None
    style = style or config["profile"]["tree_style"]
    groups = [project(config, repo.name).get("category", "Unclassified") for repo in repos]
    categories = sorted(set(groups))
    colors = {group: theme.accents[i % len(theme.accents)] for i, group in enumerate(categories)}
    links = dendrogram(repos, config["similarity"])
    order = leaves_list(links)
    size = len(repos)
    chart_height = max(390, 14 * size) if style == "radial" else max(135, 24 * size + 52)
    panel = Panel(
        theme,
        "REPOSITORY SIMILARITY DENDROGRAM",
        "Hierarchical clustering of observed repository features on a 0–1 distance scale.",
        chart_height + 42 + 18 * ((len(categories) + 2) // 3),
        right=f"{size} REPOSITORIES",
    )
    radial = style == "radial"
    center = (380, 35 + chart_height / 2)
    radius = min(150, (chart_height - 80) / 2)
    tip_x, range_x = 540, 505
    tip_offset = {index: position for position, index in enumerate(order)}
    nodes = {
        i: (
            2 * pi * tip_offset[i] / size - pi / 2 if radial else 51 + 24 * tip_offset[i],
            0.0,
            groups[i],
        )
        for i in range(size)
    }

    def position(angle, distance):
        if radial:
            r = radius * (1 - distance)
            return center[0] + r * cos(angle), center[1] + r * sin(angle)
        return tip_x - range_x * distance, angle

    for index, (a, b, distance, _) in enumerate(links):
        left, dl, gl = nodes[int(a)]
        right, dr, gr = nodes[int(b)]
        group = gl if gl == gr else None
        low, high = sorted((left, right))
        for offset, length, category in ((left, dl, gl), (right, dr, gr)):
            panel.line(
                *position(offset, length),
                *position(offset, distance),
                colors.get(category, theme.dim),
            )
        if radial:
            x1, y1 = position(low, distance)
            x2, y2 = position(high, distance)
            r = radius * (1 - distance)
            panel.add(
                "path",
                d=f"M{x1:.2f} {y1:.2f} A{r:.2f} {r:.2f} 0 {int(high - low > pi)} 1 "
                f"{x2:.2f} {y2:.2f}",
                fill="none",
                stroke=colors.get(group, theme.dim),
            )
        else:
            panel.line(
                *position(low, distance), *position(high, distance), colors.get(group, theme.dim)
            )
        nodes[size + index] = ((left + right) / 2, distance, group)
    for index, repo in enumerate(repos):
        offset, _, group = nodes[index]
        x, y = position(offset, -0.07 if radial else -0.012)
        anchor = ("end" if cos(offset) < -0.01 else "start") if radial else "start"
        panel.text(x, y + 4, shorten(repo.name, 28), fill=colors[group], size=10, anchor=anchor)
    scale_y = chart_height + 27
    for value in np.linspace(0, 1, 5):
        x = tip_x - range_x * value
        panel.line(x, scale_y - 10, x, scale_y - 6, theme.dim)
        panel.text(x, scale_y + 6, f"{value:.2f}", fill=theme.dim, size=9, anchor="middle")
    panel.line(tip_x - range_x, scale_y - 10, tip_x, scale_y - 10, theme.border)
    panel.text(562, scale_y + 3, "linkage distance", fill=theme.dim, size=9)
    for i, category in enumerate(categories):
        panel.text(
            19 + (i % 3) * 246,
            scale_y + 22 + (i // 3) * 18,
            category,
            fill=colors[category],
            size=10,
        )
    return panel.bytes()
