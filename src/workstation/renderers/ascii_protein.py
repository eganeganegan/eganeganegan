import logging
import os
import shutil
import subprocess

import numpy as np

from .molecule import project
from .svg import Panel

LOG = logging.getLogger(__name__)
VERSION = "ascii-protein 0.14.0"
DEFAULT_CHARSET = " .:-=+*#%@"


def protein_tty(molecule, settings, camera, executable):
    version = subprocess.run(
        [executable, "--version"], capture_output=True, text=True, check=True, timeout=5
    ).stdout.strip()
    if version != VERSION:
        raise ValueError(f"Expected {VERSION}, received {version}")
    yaw, pitch, roll = camera
    commands = [
        "set info off",
        "rotate yaw 25",
        "rotate pitch -15",
        f"rotate yaw {yaw}",
        f"rotate pitch {pitch}",
        f"rotate roll {roll}",
    ]
    output = subprocess.run(
        [
            executable,
            str(molecule.raw_path),
            "--snapshot",
            "--no-color",
            "--mode",
            "ca",
            "--projection",
            "ortho",
            "--renderer",
            "cells",
            "--charset",
            "ascii",
            "--width",
            str(settings["width"]),
            "--height",
            str(settings["height"]),
            "--command",
            "; ".join(commands),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    lines = output.stdout.splitlines()
    if not any(line.strip() for line in lines) or len(lines) > settings["height"]:
        raise ValueError("ProteinTTY did not return a snapshot within configured bounds")
    return lines, "ProteinTTY 0.14.0 / Cα trace"


def standalone(molecule, settings, camera):
    height, width = settings["height"], settings["width"]
    chars = settings["charset"].lstrip()
    if not chars:
        raise ValueError("ASCII charset must contain visible characters")
    mask = (
        np.isin(molecule.chain_ids, settings["chains"])
        if settings["chains"]
        else (np.ones(len(molecule.coordinates), dtype=bool))
    )
    grid = np.full((height, width), " ")
    if not mask.any():
        return [], "No points in the selected chains"
    # Terminal cells are roughly twice as tall as they are wide.
    points, depth = project(molecule.coordinates[mask], camera, 1, 1, width - 3, (height - 3) * 2)
    points[:, 1] /= 2
    segments = molecule.segments[mask]
    zbuffer = np.full((height, width), -1.0)
    for i, (point, z) in enumerate(zip(points, depth, strict=True)):
        if i and molecule.representation == "backbone" and segments[i] == segments[i - 1]:
            sample_count = max(2, int(np.ceil(np.max(np.abs(points[i - 1] - point)))) + 1)
            samples = np.linspace(points[i - 1], point, sample_count)
            depths = np.linspace(depth[i - 1], z, sample_count)
        else:
            samples, depths = [point], [z]
        for (x, y), value in zip(np.rint(samples).astype(int), depths, strict=True):
            if value >= zbuffer[y, x]:
                zbuffer[y, x] = value
                index = (
                    round(value * (len(chars) - 1)) if settings["depth_shading"] else len(chars) - 1
                )
                grid[y, x] = chars[index]
    return ["".join(row).rstrip() for row in grid], "Independent coordinate renderer"


def frame(molecule, settings, camera):
    camera = settings.get("camera", camera)
    executable = os.environ.get("PROTEINTTY_BIN") or shutil.which("ascii-protein")
    custom = (
        settings["chains"]
        or not settings["depth_shading"]
        or settings["charset"] != DEFAULT_CHARSET
    )
    if executable and settings["backend"] != "standalone" and not custom:
        try:
            return protein_tty(molecule, settings, camera, executable)
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            if settings["backend"] == "proteintty":
                raise
            LOG.warning("ProteinTTY snapshot unavailable (%s)", exc)
    elif settings["backend"] == "proteintty":
        raise ValueError(
            "ProteinTTY requires its executable and the native charset, shading and chains"
        )
    return standalone(molecule, settings, camera)


def render(theme, molecule, settings, result):
    lines, attribution = result
    panel = Panel(
        theme,
        "TERMINAL MOLECULAR SNAPSHOT",
        attribution,
        63 + 10 * settings["height"],
        right=molecule.identifier,
    )
    panel.rect(
        12, 40, 736, len(lines) * 10 + 8, settings.get("background", theme.bg), stroke=theme.border
    )
    for i, line in enumerate(lines):
        panel.text(
            380 - settings["width"] * 3,
            51 + i * 10,
            line,
            fill=settings.get("foreground", theme.green),
            size=10,
            style="white-space: pre",
        ).set("xml:space", "preserve")
    panel.text(14, panel.height - 9, attribution, fill=theme.dim, size=9)
    return panel.bytes()
