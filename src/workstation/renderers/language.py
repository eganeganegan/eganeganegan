from collections import Counter

from .svg import Panel


def aggregate(repos):
    totals = {}
    for repo in repos:
        for language, metrics in (repo.source or {}).items():
            totals.setdefault(language, Counter()).update(metrics)
    return totals


def render(theme, repos):
    totals = aggregate(repos)
    if not totals:
        return None
    ordered = sorted(totals.items(), key=lambda pair: (-pair[1]["code"], pair[0]))
    visible = ordered[:12]
    if len(ordered) > 12:
        other = Counter()
        for _, metrics in ordered[12:]:
            other.update(metrics)
        visible.append(("Other", other))
    peak = max(row["code"] for _, row in visible) or 1
    covered = sum(repo.source is not None for repo in repos)
    panel = Panel(
        theme,
        "SOURCE-CODE COMPOSITION",
        "Physical source lines from scanned public default-branch revisions.",
        81 + 24 * len(visible),
        right=f"{covered}/{len(repos)} SCANNED",
    )
    for x, label in (
        (14, "LANGUAGE"),
        (190, "SOURCE LINES"),
        (450, "CODE"),
        (525, "COMMENTS"),
        (610, "BLANK"),
        (694, "FILES"),
    ):
        panel.text(x, 48, label, size=9, fill=theme.dim)
    for i, (language, metrics) in enumerate(visible):
        y = 70 + i * 24
        panel.text(14, y + 3, language, size=10)
        panel.rect(190, y - 6, 238, 8, theme.bg)
        panel.rect(190, y - 6, 238 * metrics["code"] / peak, 8, theme.green)
        for x, key in ((450, "code"), (525, "comment"), (610, "blank"), (694, "files")):
            panel.text(x, y + 3, f"{metrics[key]:,}", size=10)
    panel.text(
        14,
        panel.height - 10,
        "Lexed line counts from GitHub source archives.",
        size=9,
        fill=theme.dim,
    )
    return panel.bytes()
