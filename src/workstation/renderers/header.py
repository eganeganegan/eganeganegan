from .molecule import draw_molecule
from .svg import Panel


def render(theme, profile, molecule, settings):
    panel = Panel(
        theme, "SCIENTIFIC COMPUTING WORKSTATION", profile["role"], 166, right=profile["identifier"]
    )
    panel.text(21, 65, profile["name"], size=28, font_weight="600")
    panel.text(22, 88, profile["role"], fill=theme.green, size=13)
    panel.text(22, 107, profile["institution"], size=12)
    panel.text(
        22,
        128,
        "Structural biology / Simulation / Cheminformatics / ML / HPC",
        fill=theme.dim,
        size=10,
    )
    panel.text(22, 148, profile["website"].removeprefix("https://"), fill=theme.blue, size=11)
    if molecule:
        panel.line(546, 43, 546, 153, theme.border)
        draw_molecule(panel, molecule, settings["camera"], (562, 43, 178, 92), mini=True)
        panel.text(738, 150, f"{molecule.identifier} / RCSB", fill=theme.dim, size=9, anchor="end")
    return panel.bytes()
