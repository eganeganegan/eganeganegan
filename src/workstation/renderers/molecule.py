import io

import numpy as np
from PIL import Image, ImageDraw

from .svg import Panel, blend, shorten


def orientation(camera):
    yaw, pitch, roll = np.radians(camera)
    cx, cy, cz = np.cos([pitch, yaw, roll])
    sx, sy, sz = np.sin([pitch, yaw, roll])
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return rz @ rx @ ry


def project(coordinates, camera, x, y, width, height):
    centered = coordinates - (coordinates.max(axis=0) + coordinates.min(axis=0)) / 2
    rotated = centered @ orientation(camera).T
    extent = np.ptp(rotated[:, :2], axis=0)
    scale = min(width / max(extent[0], 1e-6), height / max(extent[1], 1e-6))
    middle = (rotated[:, :2].max(axis=0) + rotated[:, :2].min(axis=0)) / 2
    points = (rotated[:, :2] - middle) * [scale, -scale] + [x + width / 2, y + height / 2]
    depth = rotated[:, 2]
    if np.ptp(depth):
        depth = (depth - depth.min()) / np.ptp(depth)
    else:
        depth = np.full(len(depth), 0.5)
    return points, depth


def primitives(molecule, camera, bounds, theme):
    points, depth = project(molecule.coordinates, camera, *bounds)
    chains = sorted(set(molecule.chain_ids))
    colors = {chain: theme.accents[i % len(theme.accents)] for i, chain in enumerate(chains)}
    shapes = []
    for i, point in enumerate(points):
        z = depth[i]
        joined = (
            molecule.representation == "backbone"
            and i > 0
            and molecule.segments[i] == molecule.segments[i - 1]
        )
        if joined:
            z = (z + depth[i - 1]) / 2
        fill = blend(theme.panel, colors[molecule.chain_ids[i]], 0.42 + 0.58 * z)
        shapes.append((z, fill, points[i - 1] if joined else None, point))
    return sorted(shapes, key=lambda shape: shape[0])


def draw_molecule(panel, molecule, camera, bounds, mini=False):
    for z, color, start, end in primitives(molecule, camera, bounds, panel.theme):
        if start is None:
            radius = 1.0 + z if molecule.representation == "atoms" else 1.0
            panel.circle(*end, radius if not mini else 0.8, color)
        else:
            panel.line(
                *start,
                *end,
                color,
                stroke_width=(1.0 if mini else 1.3 + 0.5 * z),
                stroke_linecap="round",
            )


def render(theme, molecule, settings):
    style = "Cα / phosphate trace" if molecule.representation == "backbone" else "Atom points"
    panel = Panel(
        theme,
        "MOLECULAR VIEWPORT",
        molecule.title,
        290,
        right=f"{molecule.identifier} / ORTHOGRAPHIC",
    )
    panel.rect(15, 44, 516, 230, theme.bg, stroke=theme.border)
    for x in range(43, 522, 34):
        panel.line(x, 155, x, 163, theme.border)
    for y in range(62, 270, 24):
        panel.line(269, y, 277, y, theme.border)
    panel.line(27, 257, 47, 257, theme.dim)
    panel.line(27, 257, 27, 237, theme.dim)
    draw_molecule(panel, molecule, settings["camera"], (44, 54, 456, 207))
    fields = [
        ("ENTRY", molecule.identifier),
        ("METHOD", (molecule.method or "Unavailable").upper()),
        ("RESOLUTION", f"{molecule.resolution} Å" if molecule.resolution else "Unavailable"),
        ("MODEL 1", f"{molecule.chains} chain(s) / {molecule.residues:,} residues"),
        ("REPRESENTATION", style),
        ("POINTS", f"{len(molecule.coordinates):,} shown · {molecule.atoms:,} atoms"),
    ]
    for i, (label, value) in enumerate(fields):
        y = 58 + 36 * i
        panel.text(548, y, label, fill=theme.dim, size=9)
        panel.text(548, y + 15, shorten(value, 30), size=10)
    panel.text(548, 274, "RCSB PROTEIN DATA BANK", fill=theme.dim, size=9)
    return panel.bytes()


def png(theme, molecule, settings):
    image = Image.new("RGB", (760, 360), theme.bg)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 759, 359), outline=theme.border)
    for z, color, start, end in primitives(molecule, settings["camera"], (28, 37, 704, 294), theme):
        x, y = end
        if start is None:
            r = 1.5 + z
            draw.ellipse((x - r, y - r, x + r, y + r), fill=color)
        else:
            draw.line((*start, *end), fill=color, width=2)
    draw.text((15, 12), f"{molecule.identifier} / RCSB PDB / ORTHOGRAPHIC", fill=theme.dim)
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()
