import gzip
import io
import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from Bio.PDB import MMCIFParser, PDBParser
from Bio.PDB.MMCIF2Dict import MMCIF2Dict
from Bio.PDB.PDBExceptions import PDBConstructionException

from .cache import Unavailable, atomic_write

LOG = logging.getLogger(__name__)


@dataclass
class Molecule:
    identifier: str
    title: str
    method: str | None
    resolution: str | None
    chains: int
    residues: int
    atoms: int
    coordinates: np.ndarray
    chain_ids: np.ndarray
    segments: np.ndarray
    raw_path: Path
    representation: str

    @property
    def url(self):
        return f"https://www.rcsb.org/structure/{self.identifier}"


def cif_metadata(path):
    metadata = MMCIF2Dict(path)

    def field(key):
        return next((x for x in metadata.get(key, []) if x not in {".", "?"}), None)

    return (
        field("_struct.title"),
        field("_exptl.method"),
        field("_refine.ls_d_res_high") or field("_em_3d_reconstruction.resolution"),
    )


def parse(path, identifier, representation="backbone", budget=4200):
    if path.suffix.lower() in {".cif", ".mmcif"}:
        parser = MMCIFParser(QUIET=True)
        structure = parser.get_structure(identifier, path)
        title, method, resolution = cif_metadata(path)
    else:
        parser = PDBParser(QUIET=True)
        structure = parser.get_structure(identifier, path)
        header = parser.get_header()
        title, method, resolution = header["name"], header["structure_method"], header["resolution"]
        if method == "unknown":
            method = None
    model = next(structure.get_models())
    coordinates, chain_ids, segments = [], [], []
    count_atoms = count_residues = 0
    chains = set()
    segment = 0
    for chain in model:
        last = {}
        for residue in chain:
            if residue.id[0] == "W":
                continue
            chains.add(chain.id)
            count_residues += 1
            count_atoms += len(residue)
            if representation == "atoms":
                selected = list(residue)
            else:
                selected = [
                    residue[name]
                    for name in ("CA", "P")
                    if name in residue
                    and (name != "CA" or residue[name].element == "C")
                    and (name != "P" or residue.id[0] == " ")
                ]
            for atom in selected:
                position = np.asarray(atom.coord)
                track = atom.name if representation == "backbone" else "all"
                previous = last.get(track)
                gap = previous is None or np.linalg.norm(position - previous[0]) > (
                    4.8 if track == "CA" else 8.5
                )
                if gap:
                    segment += 1
                run = segment if gap else previous[1]
                last[track] = position, run
                coordinates.append(position)
                chain_ids.append(chain.id)
                segments.append(run)
    if not coordinates:
        raise ValueError(f"{identifier} has no coordinates for {representation}")
    # Group polymer runs before sampling so no line bridges a chain or a missing segment.
    selection = np.argsort(segments, kind="stable")
    if len(selection) > budget:
        selection = selection[np.linspace(0, len(selection) - 1, budget, dtype=int)]
    return Molecule(
        identifier,
        " ".join((title or identifier).split()),
        method,
        str(resolution) if resolution else None,
        len(chains),
        count_residues,
        count_atoms,
        np.asarray(coordinates)[selection],
        np.asarray(chain_ids)[selection],
        np.asarray(segments)[selection],
        path,
        representation,
    )


def select(http, base, settings, today, requested=None):
    entries = settings["entries"]
    identifier = requested or entries[today.toordinal() % len(entries)]
    choices = [identifier] if requested else dict.fromkeys([identifier, settings["fallback"]])
    for choice in choices:
        directory = http.root / "pdb"
        bundled = base / "data" / "snapshots" / f"{choice}.cif"
        path = directory / f"{choice}.cif"
        if bundled.exists():
            path = bundled
        try:
            if not path.exists():
                url = f"https://files.rcsb.org/download/{choice}.cif.gz"
                blob = http.fetch(url, ttl=86400 * 30, limit=42_000_000, cache=False)
                with gzip.GzipFile(fileobj=io.BytesIO(blob)) as stream:
                    data = stream.read(96_000_001)
                if len(data) > 96_000_000:
                    raise ValueError("Expanded coordinate file exceeds size limit")
                atomic_write(path, data)
            return parse(path, choice, settings["representation"], settings["max_points"])
        except (
            Unavailable,
            OSError,
            ValueError,
            KeyError,
            StopIteration,
            PDBConstructionException,
        ) as exc:
            LOG.warning("PDB entry %s unavailable (%s)", choice, exc)
    return None
