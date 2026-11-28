from collections import Counter
from datetime import timedelta

from .svg import Panel, shorten


def frequencies(repo, today):
    if repo.commits is None:
        return None
    counts = Counter(repo.commits)
    return [counts[(today - timedelta(days=day)).isoformat()] for day in range(29, -1, -1)]


def metric(value):
    return "N/A" if value is None else str(value)


def sparkline(panel, values, x, y, width=91, height=11):
    top = max(values, default=0) or 1
    points = " ".join(
        f"{x + i * width / max(1, len(values) - 1):.2f},{y - value * height / top:.2f}"
        for i, value in enumerate(values)
    )
    panel.add("polyline", points=points, fill="none", stroke=panel.theme.green)


def render(theme, repos, today, max_rows):
    if not repos:
        return None
    repos = repos[:max_rows]
    panel = Panel(
        theme,
        "PUBLIC PROJECT MONITOR",
        "Default-branch commit dates, GitHub issue and pull request counts, releases "
        "and latest accessible Actions run.",
        94 + 24 * len(repos),
        right=today.isoformat(),
    )
    columns = [15, 195, 242, 288, 332, 416, 510, 602, 691]
    for x, label in zip(
        columns,
        (
            "REPOSITORY",
            "30D",
            "ISSUE",
            "PR",
            "RELEASE",
            "ACTIONS",
            "UPDATED",
            "ARCHIVED",
            "HISTORY",
        ),
        strict=True,
    ):
        if label == "HISTORY":
            x = 658
        panel.text(x, 48, label, fill=theme.dim, size=9)
    panel.line(11, 55, 749, 55, theme.border)
    for i, repo in enumerate(repos):
        values = frequencies(repo, today)
        y = 72 + i * 24
        if i % 2 == 0:
            panel.rect(1, y - 13, 758, 22, theme.bg)
        row = (
            shorten(repo.name, 27),
            metric(sum(values) if values is not None else None),
            metric(repo.issues),
            metric(repo.pulls),
            shorten(metric(repo.release), 12),
            shorten(metric(repo.ci), 14),
            metric(repo.updated[:10] if repo.updated else None),
            "yes" if repo.archived else "no" if repo.archived is False else "N/A",
        )
        for x, value in zip(columns, row):
            panel.text(x, y, value, fill=theme.green if x == 15 else None, size=10)
        if values is not None:
            sparkline(panel, values, 659, y, 86)
        else:
            panel.text(659, y, "N/A", fill=theme.dim, size=10)
    panel.text(
        15,
        panel.height - 10,
        "History shows daily commits with a separate scale per repository.",
        fill=theme.dim,
        size=9,
    )
    return panel.bytes()
