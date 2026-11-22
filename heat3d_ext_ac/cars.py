"""
Assetto Corsa cars, from the user's own install: the catalogue (each car's
card, `ui/ui_car.json`: name, brand, class, power, weight, drivetrain) and a car
file for the 3DHeat viewer with every car in its own shape at its true size.

A car's shape is its lowest-detail model (the last level `lods.ini` names, or
the car's main `.kn5`), its wheels where the model's `WHEEL_LF` / `WHEEL_RF` /
`WHEEL_LR` / `WHEEL_RR` nodes are. A car's physics (`data.acd`) is a packed
file the game protects; it is not opened. A model file that is not plain is
skipped and the car keeps only its card.

The car file is made on the machine the game is on, for that machine's viewer:
the shapes are the game's, and the file is never shared.
"""

from __future__ import annotations

import gzip
import json
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import __version__, kn5
from .install import read_ini, read_json

MAGIC = b"H3DCARS1"
WHEEL_NODES = ("WHEEL_LF", "WHEEL_RF", "WHEEL_LR", "WHEEL_RR")
MAX_FACES = 30_000


@dataclass
class Car:
    id: str
    folder: Path
    ui: dict = field(default_factory=dict)

    @property
    def name(self) -> str:
        return str(self.ui.get("name") or self.id).strip()

    @property
    def brand(self) -> str:
        return str(self.ui.get("brand") or "").strip()

    def year(self) -> int | None:
        y = self.ui.get("year")
        if isinstance(y, int) and 1880 < y < 2100:
            return y
        m = re.search(r"\b(19[0-9]{2}|20[0-9]{2})\b", f"{y or ''} {self.name}")
        return int(m.group(1)) if m else None

    def model_files(self) -> list[Path]:
        """The car's models from the least detailed up."""
        files: list[Path] = []
        lods = self.folder / "lods.ini"
        if lods.is_file():
            ini = read_ini(lods)
            for sec in sorted((s for s in ini if s.upper().startswith("LOD_")), key=lambda s: int(re.sub(r"\D", "", s) or 0), reverse=True):
                f = ini[sec].get("FILE")
                if f and (self.folder / f).is_file():
                    files.append(self.folder / f)
        main = self.folder / f"{self.id}.kn5"
        if main.is_file() and main not in files:
            files.append(main)
        for p in sorted(self.folder.glob("*.kn5")):
            if p not in files and "collider" not in p.name.lower():
                files.append(p)
        return files

    def card(self) -> dict:
        """The catalogue's line: what the car's own card says, in numbers where it gives them."""
        specs = self.ui.get("specs") if isinstance(self.ui.get("specs"), dict) else {}
        tags = [str(t).lstrip("#").lower() for t in self.ui.get("tags", []) if isinstance(t, str)]
        drive = next((t.upper() for t in tags if t in ("rwd", "fwd", "awd", "4wd")), None)
        out = {
            "id": self.id,
            "name": self.name,
            "brand": self.brand or None,
            "class": self.ui.get("class") or None,
            "year": self.year(),
            "country": self.ui.get("country") or None,
            "drivetrain": "AWD" if drive == "4WD" else drive,
            "powerBhp": _number(specs.get("bhp")),
            "torqueNm": _number(specs.get("torque")),
            "weightKg": _number(specs.get("weight")),
            "topSpeedKmh": _number(specs.get("topspeed")),
            "acceleration": specs.get("acceleration") or None,
            "powerToWeight": specs.get("pwratio") or None,
            "tags": tags,
            "origin": "game" if self.id.startswith("ks_") or "kunos" in str(self.ui.get("author", "")).lower() else "mod",
        }
        return {k: v for k, v in out.items() if v not in (None, [], "")}


def _number(raw) -> float | None:
    if isinstance(raw, (int, float)):
        return float(raw)
    m = re.search(r"[\d]+(?:[.,]\d+)?", str(raw or "").replace(" ", ""))
    return float(m.group(0).replace(",", ".")) if m else None


def all_cars(install: Path) -> list[Car]:
    root = install / "content" / "cars"
    if not root.is_dir():
        return []
    out = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        ui = folder / "ui" / "ui_car.json"
        out.append(Car(folder.name, folder, read_json(ui) if ui.is_file() else {}))
    return out


# ----------------------------------------------------------------- shapes


@dataclass
class Shape:
    positions: np.ndarray  # (n, 3) metres, x right, y up, z forward
    faces: np.ndarray  # (m, 3)
    wheels: list[list[float]]  # x, y, z, radius: FL, FR, RL, RR
    height: float
    length: float


def shape(model: kn5.Model) -> Shape | None:
    """The car's body in the viewer's car axes, its wheels apart. None without its four wheel nodes."""
    nodes = {d.name: d for d in model.dummies}
    if not all(n in nodes for n in WHEEL_NODES):
        return None
    centres = np.array([nodes[n].position for n in WHEEL_NODES], dtype=np.float64)
    radii = []
    for n in WHEEL_NODES:
        pts = [m.world_positions() for m in model.meshes if n in m.path or m.name.upper().startswith(n)]
        if pts:
            p = np.concatenate(pts)
            radii.append(float((p[:, 1].max() - p[:, 1].min()) / 2))
        else:
            radii.append(0.0)
    known = [r for r in radii if 0.15 < r < 0.8]
    radii = [r if 0.15 < r < 0.8 else (float(np.mean(known)) if known else 0.32) for r in radii]
    forward = (centres[0] + centres[1]) / 2 - (centres[2] + centres[3]) / 2
    forward[1] = 0
    left = (centres[0] + centres[2]) / 2 - (centres[1] + centres[3]) / 2
    left[1] = 0
    if np.linalg.norm(forward) < 0.5 or np.linalg.norm(left) < 0.5:
        return None
    fz = forward / np.linalg.norm(forward)
    # The car's own right, from which wheels the model calls left and right:
    # whichever way round the game's world is, the shape keeps its sides.
    right = -left / np.linalg.norm(left)
    meshes = [m for m in model.meshes if m.visible and not any(n in m.path or m.name.upper().startswith(n) for n in WHEEL_NODES)]
    if not meshes:
        return None
    body = [m.world_positions() for m in meshes]
    faces = []
    base = 0
    for m in meshes:
        faces.append(m.indices + base)
        base += len(m.positions)
    pts = np.concatenate(body)
    tri = np.concatenate(faces)
    ground = float(np.mean(centres[:, 1] - np.array(radii)))
    mid = (centres.max(axis=0) + centres.min(axis=0)) / 2

    def local(p: np.ndarray) -> np.ndarray:
        d = p - np.array([mid[0], ground, mid[2]])
        return np.c_[d @ right, d[:, 1], d @ fz]

    pos = local(pts)
    wheels = [[*map(float, local(centres[k : k + 1])[0]), radii[k]] for k in range(4)]
    pos, tri = simplify(pos, tri, MAX_FACES)
    return Shape(pos, tri, [[round(v, 4) for v in w] for w in wheels], float(pos[:, 1].max()), float(np.ptp(pos[:, 2])))


def simplify(pos: np.ndarray, tri: np.ndarray, faces: int) -> tuple[np.ndarray, np.ndarray]:
    """Vertex clustering on a grid made coarser until the shape fits `faces` and 16-bit indices."""
    cell = 0.0
    p, t = pos, tri
    while len(t) > faces or len(p) > 65_000:
        cell = 0.01 if cell == 0 else cell * 1.5
        key = np.floor(pos / cell).astype(np.int64)
        _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
        inverse = inverse.reshape(-1)
        sums = np.zeros((len(first), 3))
        np.add.at(sums, inverse, pos)
        counts = np.bincount(inverse, minlength=len(first))[:, None]
        p = sums / counts
        t = inverse[tri]
        t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
        t = np.unique(np.sort(t, axis=1), axis=0) if len(t) else t
        if cell > 1.0:
            break
    # Only the vertices still in use.
    used, remap = np.unique(t, return_inverse=True)
    return p[used], remap.reshape(-1, 3).astype(np.uint32)


def pack(cars: list[tuple[Car, Shape]], path: Path, *, source: str = "assetto-corsa") -> int:
    """The viewer's car file (`.h3dcars`): a JSON header, then per car int16 millimetre vertices and 16-bit faces; gzip."""
    data = bytearray()
    entries = []
    for car, s in cars:
        verts = np.clip(np.round(s.positions * 1000), -32767, 32767).astype("<i2")
        while len(data) % 2:
            data.append(0)
        vertex_at = len(data)
        data += verts.tobytes()
        face_at = len(data)
        data += s.faces.astype("<u2").tobytes()
        brand = car.brand or car.name.split(" ")[0]
        model = car.name[len(brand):].strip() if car.name.lower().startswith(brand.lower()) else car.name
        entries.append({
            "key": car.id, "ordinals": [], "make": brand, "model": model or car.id, "year": car.year(),
            "height": round(s.height, 3), "length": round(s.length, 3), "wheels": s.wheels, "lights": [],
            "vertexAt": vertex_at, "vertices": int(len(verts)), "faceAt": face_at, "faces": int(len(s.faces)),
        })
    header = json.dumps({"version": 1, "game": "assetto-corsa", "source": f"{source} {__version__}", "cars": entries}).encode()
    out = bytearray(MAGIC + struct.pack("<I", len(header)) + header)
    out += bytes(-len(out) & 3)
    out += data
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = gzip.compress(bytes(out), compresslevel=6)
    path.write_bytes(raw)
    return len(raw)


def build_pack(install: Path, out: Path, *, only: list[str] | None = None, log=print) -> dict:
    """Every car's shape into one car file; returns counts and the cars skipped, with why."""
    done: list[tuple[Car, Shape]] = []
    skipped: dict[str, str] = {}
    for car in all_cars(install):
        if only and car.id not in only:
            continue
        why = "no model file"
        for f in car.model_files():
            if not kn5.is_plain(f):
                why = f"{f.name} is not a plain model file"
                continue
            try:
                s = shape(kn5.read(f))
            except kn5.Unreadable as e:
                why = f"{f.name}: {e}"
                continue
            if s is None:
                why = f"{f.name} has no four wheel nodes"
                continue
            done.append((car, s))
            break
        else:
            skipped[car.id] = why
            log(f"  {car.id}: skipped, {why}")
    size = pack(done, out) if done else 0
    if done:
        log(f"wrote {out} ({size} bytes): {len(done)} cars, {len(skipped)} skipped")
    return {"cars": len(done), "skipped": skipped, "bytes": size}
