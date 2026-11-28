import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from .svg import Panel, shorten

MODES = {"comparison", "speedup", "strong-scaling", "weak-scaling", "historical"}
METRICS = {"runtime", "throughput", "memory"}


@dataclass
class Benchmark:
    project: str
    benchmark: str
    suite: str
    mode: str
    metric: str
    hardware: str
    operating_system: str
    version: str
    commit: str
    compiler: str
    flags: list[str]
    problem_size: dict
    runtime: dict
    throughput: dict | None
    repetitions: int
    date: str
    label: str
    workers: int = 1
    memory: dict | None = None

    @classmethod
    def parse(cls, record):
        result = cls(**record)
        date.fromisoformat(result.date)
        if result.mode not in MODES or result.metric not in METRICS:
            raise ValueError("Unknown benchmark mode or metric")
        if result.mode in {"speedup", "strong-scaling", "weak-scaling"} and (
            result.metric != "runtime"
        ):
            raise ValueError("Speedup and scaling charts require the runtime metric")
        if not re.fullmatch(r"[a-fA-F0-9]{7,64}", result.commit):
            raise ValueError("A Git commit hash is required")
        if not result.problem_size or type(result.repetitions) is not int or result.repetitions < 1:
            raise ValueError("Problem size and positive repetition count are required")
        if type(result.workers) is not int or result.workers < 1:
            raise ValueError("A positive worker count is required")
        required = [
            result.project,
            result.benchmark,
            result.suite,
            result.hardware,
            result.operating_system,
            result.version,
            result.compiler,
            result.label,
        ]
        if not all(isinstance(value, str) and value.strip() for value in required):
            raise ValueError("Benchmark provenance and labels must be nonempty strings")
        if not isinstance(result.flags, list) or any(not isinstance(x, str) for x in result.flags):
            raise ValueError("Compiler flags must be a list of strings")
        if not isinstance(result.problem_size, dict):
            raise ValueError("Problem size must be an object")
        if not result.runtime or getattr(result, result.metric) is None:
            raise ValueError("Runtime and the selected metric are required")
        for metric in (result.runtime, result.throughput, result.memory):
            if metric is None:
                continue
            value, unit, variability = metric["value"], metric["unit"], metric.get("stddev")
            if not unit or not math.isfinite(value) or value <= 0:
                raise ValueError("Metrics require positive finite values with units")
            if variability is not None and (not math.isfinite(variability) or variability < 0):
                raise ValueError("Standard deviation must be nonnegative")
        return result


def load(folder):
    families = defaultdict(list)
    for path in sorted(folder.glob("*.json")):
        try:
            items = json.loads(path.read_text())
            for record in items if isinstance(items, list) else [items]:
                row = Benchmark.parse(record)
                metric = getattr(row, row.metric)
                key = (row.project, row.benchmark, row.suite, row.mode, row.metric, metric["unit"])
                families[key].append(row)
        except (TypeError, KeyError, ValueError, AttributeError) as exc:
            raise ValueError(f"Invalid benchmark record in {path}: {exc}") from exc
    return dict(families)


def comparison_key(record, *, hardware=True, problem=True, revision=True):
    return (
        (record.hardware, record.operating_system) if hardware else None,
        json.dumps(record.problem_size, sort_keys=True) if problem else None,
        (record.version, record.commit) if revision else None,
        record.compiler,
        tuple(record.flags),
    )


def series(rows):
    mode = rows[0].mode
    if mode == "comparison":
        return sorted(rows, key=lambda row: (row.label, row.date, row.hardware))
    if mode == "historical":
        return sorted(rows, key=lambda row: row.date)
    return sorted(rows, key=lambda row: row.workers)


def render(theme, key, rows):
    project, name, suite, mode, metric_name, unit = key
    rows = series(rows)
    scaling = mode in {"speedup", "strong-scaling", "weak-scaling"}
    # Relative speedups and longitudinal lines require matching environments by construction.
    if (
        mode in {"historical", "speedup", "strong-scaling", "weak-scaling"}
        and len(
            {
                comparison_key(row, problem=mode != "weak-scaling", revision=mode != "historical")
                for row in rows
            }
        )
        > 1
    ):
        raise ValueError(f"{suite} mixes incompatible systems or workloads for {mode}")
    if mode == "weak-scaling" and (
        any(row.problem_size.get("per_worker") is None for row in rows)
        or len({json.dumps(row.problem_size["per_worker"], sort_keys=True) for row in rows}) != 1
    ):
        raise ValueError(f"{suite} needs a common problem_size.per_worker for weak scaling")
    if scaling and len({row.workers for row in rows}) != len(rows):
        raise ValueError(f"{suite} has multiple results for the same worker count")
    unlike = len({comparison_key(row) for row in rows}) > 1
    panel = Panel(
        theme,
        "BENCHMARK / " + shorten(name.upper(), 48),
        f"{project} / {suite} / {mode}",
        278,
        right=shorten(project.upper(), 28),
    )
    if mode == "comparison" and unlike:
        panel.text(
            745,
            49,
            "MIXED SYSTEMS OR CONFIGURATIONS • SEE RUN DETAILS",
            fill=theme.amber,
            size=9,
            anchor="end",
        )
    records = [getattr(row, metric_name) for row in rows]
    values = [entry["value"] for entry in records]
    deviations = [entry.get("stddev") for entry in records]
    y_label = f"{metric_name} ({unit})"
    if mode in {"speedup", "strong-scaling"}:
        baseline = values[0]
        sd = deviations[0]
        deviations = [
            (baseline / value) * math.hypot(sd / baseline, error / value)
            if sd is not None and error is not None
            else None
            for value, error in zip(values, deviations, strict=True)
        ]
        deviations[0] = None  # The baseline divided by itself is exactly one.
        values = [baseline / value for value in values]
        y_label = f"speedup (× vs {rows[0].workers} workers)"
    elif mode == "weak-scaling":
        y_label = f"runtime ({unit}) / fixed problem size per worker"
    panel.text(20, 49, y_label, fill=theme.dim, size=9)
    top = max(value + (error or 0) for value, error in zip(values, deviations, strict=True)) * 1.08
    left, right, bottom, height = 70, 725, 210, 145
    for i in range(5):
        y = bottom - i * height / 4
        panel.line(left, y, right, y, theme.border)
        panel.text(left - 5, y + 3, f"{i * top / 4:.3g}", anchor="end", size=9)
    historical = mode == "historical"
    x_data = [
        row.workers if scaling else date.fromisoformat(row.date).toordinal() if historical else i
        for i, row in enumerate(rows)
    ]
    span = max(x_data) - min(x_data)
    coordinates = [
        (
            left + 25 + (right - left - 50) * ((raw - min(x_data)) / span if span else 0.5),
            bottom - value / top * height,
        )
        for raw, value in zip(x_data, values, strict=True)
    ]
    if mode != "comparison":
        panel.add(
            "polyline",
            points=" ".join(f"{x:.2f},{y:.2f}" for x, y in coordinates),
            fill="none",
            stroke=theme.blue,
        )
    label_stride = max(1, math.ceil(len(rows) / 8))
    for i, (row, (x, y), error) in enumerate(zip(rows, coordinates, deviations, strict=True)):
        panel.circle(x, y, 3.5, theme.green)
        if error is not None:
            length = error / top * height
            panel.line(x, y - length, x, min(bottom, y + length), theme.amber)
            panel.line(x - 3, y - length, x + 3, y - length, theme.amber)
            panel.line(x - 3, min(bottom, y + length), x + 3, min(bottom, y + length), theme.amber)
        if i % label_stride == 0:
            label = str(row.workers) if scaling else row.date if historical else row.label
            panel.text(x, 228, shorten(label, 13), anchor="middle", size=9)
    panel.text(
        20,
        260,
        "Workers" if scaling else "Run date" if historical else "Configuration",
        fill=theme.dim,
        size=9,
    )
    legend = "● measured" if mode not in {"speedup", "strong-scaling"} else "● relative to baseline"
    if any(error is not None for error in deviations):
        legend += (
            "   | ±1 SD" if mode not in {"speedup", "strong-scaling"} else "   | propagated SD"
        )
    panel.text(745, 260, legend, anchor="end", size=9, fill=theme.dim)
    return panel.bytes()
