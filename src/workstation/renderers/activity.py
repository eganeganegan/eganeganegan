from collections import Counter
from datetime import date, timedelta
from math import ceil

from .process_monitor import frequencies, sparkline
from .svg import Panel, shorten


def monthly(counts):
    result = Counter()
    for day, count in counts.items():
        result[day[:7]] += count
    return dict(sorted(result.items()))


def render(theme, counts, summaries):
    if not counts:
        return None
    start = date.fromisoformat(min(counts))
    sunday = start - timedelta(days=(start.weekday() + 1) % 7)
    day_count = (date.fromisoformat(max(counts)) - sunday).days + 1
    cell = min(13, 696 // ceil(day_count / 7))
    highest = max(counts.values())
    step = max(1, ceil(highest / 4))
    panel = Panel(
        theme,
        "GITHUB CONTRIBUTION MATRIX",
        f"{sum(counts.values()):,} contributions from {min(counts)} to {max(counts)}",
        184,
        right=f"{sum(counts.values()):,} CONTRIBUTIONS",
    )
    for row, name in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        panel.text(15, 56 + (row + 1) * cell - 2, name, fill=theme.dim, size=9)
    label_week = -5
    for timestamp, count in sorted(counts.items()):
        day = date.fromisoformat(timestamp)
        col, row = divmod((day - sunday).days, 7)
        x, y = 45 + col * cell, 56 + row * cell
        palette = min(4, ceil(count / step))
        square = panel.rect(x, y, cell - 2, cell - 2, theme.heat[palette])
        from xml.etree.ElementTree import SubElement

        SubElement(square, "title").text = f"{day} · {count} contributions"
        if (day.day <= 7 or day == start) and col - label_week >= 4:
            panel.text(x, 50, day.strftime("%b"), fill=theme.dim, size=9)
            label_week = col
    legend = [("0", theme.heat[0])] + [
        (str(low) if low == high else f"{low}–{high}", theme.heat[i])
        for i in range(1, 5)
        if (low := (i - 1) * step + 1) <= (high := min(highest, i * step))
    ]
    for i, (label, color) in enumerate(legend):
        panel.rect(45 + i * 69, 151, 10, 10, color, stroke=theme.border)
        panel.text(59 + i * 69, 160, label, size=9)
    values = {
        "active_days": f"{sum(x > 0 for x in counts.values())} active days",
        "peak_day": f"{highest} peak / day",
        "peak_month": f"{max(monthly(counts).values())} peak / month",
    }
    summary = "  /  ".join(values[k] for k in summaries if k in values)
    panel.text(745, 175, summary, fill=theme.dim, anchor="end", size=9)
    return panel.bytes()


def render_commits(theme, repos, today):
    histories = [
        (repo.name, values) for repo in repos if (values := frequencies(repo, today)) is not None
    ]
    if not histories:
        return None
    panel = Panel(
        theme,
        "DEFAULT-BRANCH COMMIT FREQUENCY",
        "Daily commit counts for each displayed public repository over 30 UTC days.",
        62 + 23 * len(histories),
        right=today.isoformat(),
    )
    max_count = max(max(counts) for _, counts in histories) or 1
    for i, (name, counts) in enumerate(histories):
        y = 55 + 23 * i
        panel.text(15, y, shorten(name, 28), size=10)
        panel.text(725, y, str(sum(counts)), anchor="end", size=10)
        # Pad outside the visible view to retain a common scale in each row.
        top = max(counts) or 1
        sparkline(panel, counts, 220, y, width=477, height=15 * top / max_count)
    panel.text(
        15,
        panel.height - 8,
        f"30 days / shared scale / maximum {max_count} per day",
        size=9,
        fill=theme.dim,
    )
    return panel.bytes()
