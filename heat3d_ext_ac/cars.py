"""
Assetto Corsa cars, from the user's own install: the catalogue (each car's
card, `ui/ui_car.json`: name, brand, class, power, weight, drivetrain) and a car
file for the 3DHeat viewer with every car in its own shape at its true size.

A car is drawn as the game draws it: every level of detail `lods.ini` names,
the finest (the car's main `.kn5`) whole and unreduced, each coarser one as the
game has it. Each level is the body and the four wheels apart (what sits under
the model's `WHEEL_LF` / `WHEEL_RF` / `WHEEL_LR` / `WHEEL_RR` nodes: tyre, rim,
disc), so the viewer can turn and steer them, with each face's material: its
kind (paint, glass, a lamp, tyre, rim, chrome, trim, interior) and the average
colour of its diffuse texture where the file embeds one. A car's physics
(`data.acd`) is a packed file the game protects; it is not opened. A model file
that is not plain is skipped and the car keeps only its card.

With textures (the default, file version 3) each piece also carries its
texture coordinates and each material its images from the car's default skin:
base colour, normal map, roughness/metal map, alpha mode (see `carskins.py`).

The car file is made on the machine the game is on, for that machine's viewer:
the shapes are the game's, and the file is never shared.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import __version__, kn5
from .install import read_ini, read_json

MAGIC = b"H3DCARS2"
FORMAT_VERSION = 2
#: Version 3: version 2 plus texture coordinates per piece and images per car (`carskins.py`).
MAGIC_V3 = b"H3DCARS3"
FORMAT_V3 = 3
WHEEL_NODES = ("WHEEL_LF", "WHEEL_RF", "WHEEL_LR", "WHEEL_RR")
#: Most vertices in one piece of a part: its triangles index them in 16 bits.
MAX_PIECE = 65_000


@dataclass
class Car:
    id: str
    folder: Path
    ui: dict = field(default_factory=dict)
    #: The install's own sound list names the car: it came with the game (or a DLC), not from a mod.
    listed: bool = False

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

    def lod_files(self) -> list[tuple[Path, float | None]]:
        """The car's models from the finest down, each with the distance the game stops drawing it at (m)."""
        files: list[tuple[Path, float | None]] = []
        lods = self.folder / "lods.ini"
        if lods.is_file():
            ini = read_ini(lods)
            for sec in sorted((s for s in ini if s.upper().startswith("LOD_")), key=lambda s: int(re.sub(r"\D", "", s) or 0)):
                f = ini[sec].get("FILE")
                if f and (self.folder / f).is_file() and all(p != self.folder / f for p, _ in files):
                    files.append((self.folder / f, _number(ini[sec].get("OUT"))))
        main = self.folder / f"{self.id}.kn5"
        if main.is_file() and all(p != main for p, _ in files):
            files.insert(0, (main, None))
        return files

    def model_files(self) -> list[Path]:
        """Every model file worth trying, finest first: the levels, then any other `.kn5` but a collider."""
        files = [p for p, _ in self.lod_files()]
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
            "origin": "game" if self.listed or self.id.startswith("ks_") or "kunos" in str(self.ui.get("author", "")).lower() else "mod",
        }
        return {k: v for k, v in out.items() if v not in (None, [], "")}


def _number(raw) -> float | None:
    if isinstance(raw, (int, float)):
        return float(raw)
    m = re.search(r"[\d]+(?:[.,]\d+)?", str(raw or "").replace(" ", ""))
    return float(m.group(0).replace(",", ".")) if m else None


def game_car_ids(install: Path) -> set[str]:
    """The cars the game's own sound list (`content/sfx/GUIDs.txt`, `event:/cars/<id>/...`) names: the game's and
    its DLCs' cars. A mod car brings its sounds in its own folder and is not in it."""
    guids = install / "content" / "sfx" / "GUIDs.txt"
    if not guids.is_file():
        return set()
    text = guids.read_text(encoding="utf-8", errors="replace")
    return {m.group(1).lower() for m in re.finditer(r"event:/cars/([^/\s]+)/", text)}


def all_cars(install: Path) -> list[Car]:
    root = install / "content" / "cars"
    if not root.is_dir():
        return []
    listed = game_car_ids(install)
    out = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        ui = folder / "ui" / "ui_car.json"
        out.append(Car(folder.name, folder, read_json(ui) if ui.is_file() else {}, folder.name.lower() in listed))
    return out


# ----------------------------------------------------------------- shapes


#: What a material is, from words in its name, shader and diffuse texture, first match wins.
KINDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("tyre", ("tyre", "tire", "kstyres")),
    ("glass", ("glass", "window", "windscreen", "windshield", "visor", "lexan", "perspex")),
    ("taillight", ("taillight", "tail_light", "taillamp", "brakelight", "brake_light", "rearlight", "rear_light", "light_r", "lights_r", "stoplight")),
    ("light", ("headlight", "head_light", "headlamp", "lamp", "light", "led", "indicator", "blinker")),
    ("rim", ("rim", "wheel", "spoke", "hub", "nut")),
    ("chrome", ("chrome", "chromed", "mirror", "exhaust", "metal", "alu", "steel")),
    ("interior", ("int_", "interior", "cockpit", "seat", "dash", "steer", "gauge", "belt", "pedal", "carpet")),
    ("paint", ("carpaint", "car_paint", "paint", "body", "livery", "skin", "exterior")),
    ("trim", ("black", "plastic", "rubber", "grill", "grille", "carbon", "matte", "trim", "mesh", "net", "under", "floor", "chassis")),
)
#: The colour of a kind when the file gives none (sRGB 0-1).
DEFAULT_COLOUR = {
    "paint": (0.8, 0.8, 0.8), "glass": (0.08, 0.09, 0.11), "light": (0.95, 0.93, 0.85), "taillight": (0.55, 0.05, 0.05),
    "tyre": (0.12, 0.12, 0.13), "rim": (0.7, 0.71, 0.74), "chrome": (0.78, 0.79, 0.82), "trim": (0.1, 0.1, 0.11),
    "interior": (0.2, 0.2, 0.21), "other": (0.5, 0.5, 0.52),
}


def material_kind(m: kn5.Material) -> str:
    """A material's kind from words in its name first (`EXT_Carpaint` is paint whatever its detail texture
    is called), then in its shader and textures."""
    text = " ".join([m.name, m.shader, *m.textures.values()]).lower()
    if m.blend == 1 and not any(w in text for w in ("light", "lamp", "led", "decal", "logo", "sticker", "number", "banner")):
        return "glass"
    for words_of in (m.name.lower(), text):
        for kind, words in KINDS:
            if any(w in words_of for w in words):
                return kind
    return "other"


def dds_average(raw: bytes) -> tuple[float, float, float] | None:
    """The average colour of a DDS image (sRGB 0-1): BC1-BC3 from their blocks' end colours, or 32/24-bit pixels. None for anything else."""
    if len(raw) < 128 or raw[:4] != b"DDS ":
        return None
    four = raw[84:88]
    body = np.frombuffer(raw, dtype=np.uint8, offset=128)
    if four in (b"DXT1", b"DXT2", b"DXT3", b"DXT4", b"DXT5"):
        block = 8 if four == b"DXT1" else 16
        colour_at = 0 if block == 8 else 8
        width, height = struct.unpack_from("<II", raw, 16)[::-1]
        n = min(len(body) // block, max(1, ((width + 3) // 4) * ((height + 3) // 4)))
        if n < 1:
            return None
        blocks = body[: n * block].reshape(n, block)
        step = max(1, n // 4096)
        blocks = blocks[::step]
        c = blocks[:, colour_at : colour_at + 4].copy().view("<u2").astype(np.int32)
        rgb = np.stack([(c >> 11) & 31, (c >> 5) & 63, c & 31], axis=-1).astype(np.float64) / np.array([31, 63, 31])
        return tuple(float(v) for v in rgb.reshape(-1, 3).mean(axis=0))  # type: ignore[return-value]
    bits = struct.unpack_from("<I", raw, 88)[0]
    if bits in (24, 32) and not four.strip(b"\0"):
        size = bits // 8
        n = len(body) // size
        if n < 1:
            return None
        px = body[: n * size].reshape(n, size)[:: max(1, n // 65536)].astype(np.float64) / 255
        r_mask = struct.unpack_from("<I", raw, 92)[0]
        order = (2, 1, 0) if r_mask == 0x00FF0000 else (0, 1, 2)
        return tuple(float(px[:, k].mean()) for k in order)  # type: ignore[return-value]
    return None


def material_entry(m: kn5.Material, model: kn5.Model) -> dict:
    kind = material_kind(m)
    colour = None
    tex = m.textures.get("txDiffuse")
    if tex and model.data is not None and tex in model.texture_spans:
        at, size = model.texture_spans[tex]
        colour = dds_average(model.data[at : at + size])
    out = {"name": m.name, "kind": kind, "colour": [round(v, 3) for v in (colour or DEFAULT_COLOUR[kind])]}
    if kind == "glass":
        out["alpha"] = 0.45
    return out


@dataclass
class Piece:
    positions: np.ndarray  # (n, 3) metres, car axes
    normals: np.ndarray | None  # (n, 3)
    faces: np.ndarray  # (m, 3) into this piece
    groups: list[tuple[int, int]]  # (material, face count), tiling the faces in order
    uvs: np.ndarray | None = None  # (n, 2) float32, glTF's v (0 = the image's top)


@dataclass
class Part:
    name: str
    role: str  # body | wheel
    pivot: list[float]
    pieces: list[Piece]
    wheel: int | None = None

    @property
    def faces(self) -> int:
        return sum(len(p.faces) for p in self.pieces)


@dataclass
class Lod:
    parts: list[Part]
    distance: float | None = None


@dataclass
class Shape:
    lods: list[Lod]
    materials: list[dict]
    wheels: list[list[float]]  # x, y, z, radius: FL, FR, RL, RR
    lights: list[list[float]]
    height: float
    length: float
    #: Per material: the kn5 material and the model it was first seen in (for its textures).
    sources: list = field(default_factory=list)
    #: The car's images once dressed (`carskins.dress`): [{"data", "mime", "width", "height"}].
    images: list[dict] = field(default_factory=list)

    def shares(self) -> list[float]:
        """Each material's share of the finest level's faces."""
        count = np.zeros(len(self.materials))
        for part in self.lods[0].parts:
            for p in part.pieces:
                for mat, n in p.groups:
                    count[mat] += n
        total = count.sum() or 1.0
        return [float(c / total) for c in count]

    @property
    def positions(self) -> np.ndarray:
        """The finest level's vertices, every part."""
        return np.concatenate([p.positions for part in self.lods[0].parts for p in part.pieces])


@dataclass
class Frame:
    """The car's own axes in a model's world: x right, y up from the road, z forward, about the wheels' middle."""

    origin: np.ndarray
    right: np.ndarray
    forward: np.ndarray
    centres: np.ndarray
    radii: list[float]

    def local(self, p: np.ndarray) -> np.ndarray:
        d = p - self.origin
        return np.c_[d @ self.right, d[:, 1], d @ self.forward]

    def turn(self, n: np.ndarray) -> np.ndarray:
        return np.c_[n @ self.right, n[:, 1], n @ self.forward]


def wheel_of(m: kn5.Mesh) -> int | None:
    """Which wheel a mesh turns with (0-3: FL, FR, RL, RR), by the wheel node it hangs under or its own name."""
    for k, n in enumerate(WHEEL_NODES):
        if n in m.path or m.name.upper().startswith(n):
            return k
    return None


def drawn(m: kn5.Mesh, model: kn5.Model) -> bool:
    """Whether the game draws a mesh on the car seen from outside."""
    if not m.visible or not m.renderable or not len(m.indices):
        return False
    words = " ".join([m.name, *m.path]).upper()
    if "BLUR" in words or "SHADOW" in words or "COLLIDER" in words:
        return False
    # Broken glass: drawn by the game only once the car is damaged.
    if 0 <= m.material < len(model.materials) and model.materials[m.material].shader in ("ksBrokenGlass",):
        return False
    # The cockpit is in the file twice: high detail for the driver's eye, low from outside.
    if ("COCKPIT_HR" in words or "STEER_HR" in words) and any("COCKPIT_LR" in " ".join([d.name, *d.path]).upper() for d in model.dummies):
        return False
    return True


def frame_of(model: kn5.Model) -> Frame | None:
    nodes = {d.name: d for d in model.dummies}
    if not all(n in nodes for n in WHEEL_NODES):
        return None
    centres = np.array([nodes[n].position for n in WHEEL_NODES], dtype=np.float64)
    radii = []
    for k in range(4):
        pts = [m.world_positions() for m in model.meshes if wheel_of(m) == k and drawn(m, model)]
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
    # The car's own right, from which wheels the model calls left and right:
    # whichever way round the game's world is, the shape keeps its sides.
    right = -left / np.linalg.norm(left)
    ground = float(np.mean(centres[:, 1] - np.array(radii)))
    mid = (centres.max(axis=0) + centres.min(axis=0)) / 2
    return Frame(np.array([mid[0], ground, mid[2]]), right, forward / np.linalg.norm(forward), centres, radii)


def pieces(pos: np.ndarray, nrm: np.ndarray | None, tri: np.ndarray, mat: np.ndarray, uv: np.ndarray | None = None) -> list[Piece]:
    """A part's triangles, sorted by material, cut into pieces of at most `MAX_PIECE` vertices each."""
    order = np.argsort(mat, kind="stable")
    tri, mat = tri[order], mat[order]
    out: list[Piece] = []
    start = 0
    while start < len(tri):
        end = len(tri)
        if len(np.unique(tri[start:end])) > MAX_PIECE:
            lo, hi = start + 1, end  # the longest run that fits: lo fits, hi may not
            while hi - lo > 1:
                mid = (lo + hi) // 2
                if len(np.unique(tri[start:mid])) <= MAX_PIECE:
                    lo = mid
                else:
                    hi = mid
            end = lo if len(np.unique(tri[start:hi])) > MAX_PIECE else hi
        used, local = np.unique(tri[start:end], return_inverse=True)
        m = mat[start:end]
        cuts = np.flatnonzero(np.diff(m)) + 1
        runs = np.split(m, cuts)
        out.append(Piece(pos[used], None if nrm is None else nrm[used], local.reshape(-1, 3).astype(np.uint32), [(int(r[0]), len(r)) for r in runs],
                         None if uv is None else uv[used]))
        start = end
    return out


def lod_parts(model: kn5.Model, frame: Frame, materials: dict[str, int], entries: list[dict], sources: list | None = None) -> list[Part]:
    """One level's body and wheels in the car's axes; `materials` (name to index), `entries` and `sources` grow with any material not seen before."""
    groups: dict[int | None, list[kn5.Mesh]] = {}
    for m in model.meshes:
        if drawn(m, model):
            groups.setdefault(wheel_of(m), []).append(m)
    parts = []
    for wheel in (None, 0, 1, 2, 3):
        meshes = groups.get(wheel, [])
        if not meshes:
            continue
        pos, nrm, tri, mat, uv = [], [], [], [], []
        base = 0
        for m in meshes:
            mm = model.materials[m.material] if 0 <= m.material < len(model.materials) else kn5.Material("default", "")
            key = mm.name
            if key not in materials:
                materials[key] = len(materials)
                entries.append(material_entry(mm, model))
                if sources is not None:
                    sources.append((mm, model))
            pos.append(frame.local(m.world_positions()))
            n = m.world_normals()
            nrm.append(frame.turn(n) if n is not None else np.zeros((len(m.positions), 3)))
            tri.append(m.indices + base)
            mat.append(np.full(len(m.indices), materials[key], dtype=np.int32))
            uv.append(m.uvs if m.uvs is not None else np.zeros((len(m.positions), 2), np.float32))
            base += len(m.positions)
        all_tri = np.concatenate(tri)
        pivot = [0.0, 0.0, 0.0] if wheel is None else [float(v) for v in frame.local(frame.centres[wheel : wheel + 1])[0]]
        parts.append(Part(
            "body" if wheel is None else WHEEL_NODES[wheel].lower(), "body" if wheel is None else "wheel",
            [round(v, 4) for v in pivot], pieces(np.concatenate(pos), np.concatenate(nrm), all_tri, np.concatenate(mat),
                                                 np.concatenate(uv).astype(np.float32)), wheel,
        ))
    return parts


def shape(models: list[tuple[kn5.Model, float | None]]) -> Shape | None:
    """A car from its levels of detail (finest first) in the car's axes, the axes taken from the finest. None without its four wheel nodes."""
    if not models:
        return None
    frame = frame_of(models[0][0])
    if frame is None:
        return None
    entries: list[dict] = []
    sources: list = []
    index: dict[str, int] = {}
    lods = []
    for model, distance in models:
        parts = lod_parts(model, frame, index, entries, sources)
        if any(p.role == "body" for p in parts):
            lods.append(Lod(parts, distance))
    if not lods:
        return None
    wheels = [[*map(float, frame.local(frame.centres[k : k + 1])[0]), frame.radii[k]] for k in range(4)]
    body = np.concatenate([p.positions for part in lods[0].parts if part.role == "body" for p in part.pieces])
    lights = tail_lights(lods[0], entries)
    return Shape(lods, entries, [[round(v, 4) for v in w] for w in wheels], lights, float(body[:, 1].max()), float(np.ptp(body[:, 2])), sources)


def tail_lights(lod: Lod, materials: list[dict]) -> list[list[float]]:
    """The middle of each side's tail-lamp faces, where the materials say which they are."""
    pts = []
    for part in lod.parts:
        if part.role != "body":
            continue
        for p in part.pieces:
            at = 0
            for mat, n in p.groups:
                if materials[mat]["kind"] == "taillight":
                    pts.append(p.positions[p.faces[at : at + n].reshape(-1)])
                at += n
    if not pts:
        return []
    p = np.concatenate(pts)
    p = p[p[:, 2] < np.median(p[:, 2]) + 0.3]
    out = []
    for side in (p[p[:, 0] < 0], p[p[:, 0] >= 0]):
        if len(side):
            out.append([round(float(v), 4) for v in side.mean(axis=0)])
    return out


def car_blob(s: Shape, *, uvs: bool = False) -> tuple[bytes, list[dict]]:
    """A car's buffers, and its levels as the header describes them (offsets into the buffers); `uvs` adds
    each piece's texture coordinates (`uvAt`, float32, 4-byte aligned) for a version 3 file."""
    data = bytearray()

    def put(raw: bytes, align: int = 2) -> int:
        while len(data) % align:
            data.append(0)
        at = len(data)
        data.extend(raw)
        return at

    lods = []
    for lod in s.lods:
        parts = []
        for part in lod.parts:
            pcs = []
            for p in part.pieces:
                vertex_at = put(np.clip(np.round(p.positions * 1000), -32767, 32767).astype("<i2").tobytes())
                normal_at = -1
                if p.normals is not None and np.any(p.normals):
                    normal_at = put(np.clip(np.round(p.normals * 127), -127, 127).astype("i1").tobytes())
                face_at = put(p.faces.astype("<u2").tobytes())
                piece = {"vertexAt": vertex_at, "vertices": int(len(p.positions)), "normalAt": normal_at,
                         "faceAt": face_at, "faces": int(len(p.faces)), "groups": [list(g) for g in p.groups]}
                if uvs:
                    ok = p.uvs is not None and len(p.uvs) == len(p.positions) and np.isfinite(p.uvs).all()
                    piece["uvAt"] = put(np.ascontiguousarray(p.uvs, dtype="<f4").tobytes(), 4) if ok else -1
                pcs.append(piece)
            entry = {"name": part.name, "role": part.role, "pivot": part.pivot, "pieces": pcs}
            if part.wheel is not None:
                entry["wheel"] = part.wheel
            parts.append(entry)
        out = {"parts": parts}
        if lod.distance is not None:
            out["distance"] = lod.distance
        lods.append(out)
    return bytes(data), lods


def write_file(path: Path, head: dict, entries: list[dict], blobs: list[bytes], images: list[list[dict]] | None = None) -> int:
    """
    A car file: magic, a u32 header length, the JSON header (`head` with `version` and `cars` = `entries`),
    spaces to a multiple of 4, then - version 3 - every image once (each 4-byte aligned, the same bytes
    written once for every car that has them), then each car's buffers as one gzip member. `images` (version
    3) is per car its images as `carskins.dress` gives them; each car's entry gets `images: [{at, bytes, mime,
    width, height}]` with `at` the image's offset in the file. Returns the file's size.
    """
    v3 = images is not None
    magic = MAGIC_V3 if v3 else MAGIC
    head = {**head, "version": FORMAT_V3 if v3 else FORMAT_VERSION, "cars": entries}
    # The distinct images, in order of first use.
    shelf: list[bytes] = []
    where: dict[str, int] = {}
    per_car: list[list[int]] = []
    for car_images in images or []:
        idx = []
        for im in car_images:
            digest = hashlib.sha1(im["data"]).hexdigest()
            if digest not in where:
                where[digest] = len(shelf)
                shelf.append(im["data"])
            idx.append(where[digest])
        per_car.append(idx)

    def header() -> bytes:
        return json.dumps(head, separators=(",", ":")).encode()

    # The offsets live in the header, whose length they change: settle them in a few rounds.
    for _ in range(6):
        start = 12 + len(header())
        start += -start & 3
        at = start
        offsets = []
        for raw in shelf:
            offsets.append(at)
            at += len(raw) + (-len(raw) & 3)
        for e, b in zip(entries, blobs):
            e["dataAt"] = at
            at += len(b)
        for e, idx, car_images in zip(entries, per_car, images or []):
            e["images"] = [{"at": offsets[k], "bytes": len(shelf[k]), "mime": im["mime"], "width": im["width"], "height": im["height"]}
                           for k, im in zip(idx, car_images)]
        h = header()
        if 12 + len(h) + (-(12 + len(h)) & 3) == start:
            break
    else:
        raise RuntimeError("the car file's header did not settle")
    out = bytearray(magic + struct.pack("<I", len(h)) + h)
    out += b" " * (-len(out) & 3)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write(out)
        for raw in shelf:
            f.write(raw)
            f.write(b"\0" * (-len(raw) & 3))
        for b in blobs:
            f.write(b)
    return path.stat().st_size


def pack(cars: list[tuple[Car, Shape]], path: Path, *, source: str = "assetto-corsa", textures: bool = False) -> int:
    """
    The viewer's car file (`.h3dcars`): version 2 (`H3DCARS2`: int16 millimetre vertices, int8 normals,
    16-bit faces per piece, one gzip member per car) or, with `textures`, version 3 (`H3DCARS3`: also each
    piece's texture coordinates and each car's images, see `write_file`). Shapes must be dressed
    (`carskins.dress`) for their materials to name images.
    """
    blobs = []
    entries = []
    for car, s in cars:
        raw, lods = car_blob(s, uvs=textures)
        blob = gzip.compress(raw, compresslevel=6)
        blobs.append(blob)
        brand = car.brand or car.name.split(" ")[0]
        model = car.name[len(brand):].strip() if car.name.lower().startswith(brand.lower()) else car.name
        entries.append({
            "key": car.id, "ordinals": [], "make": brand, "model": model or car.id, "year": car.year(),
            "height": round(s.height, 3), "length": round(s.length, 3), "wheels": s.wheels, "lights": s.lights,
            "materials": s.materials, "lods": lods, "dataAt": 0, "dataBytes": len(blob), "rawBytes": len(raw),
        })
    head = {"format": "heat3d-cars", "game": "assetto-corsa", "source": f"{source} {__version__}"}
    return write_file(path, head, entries, blobs, [s.images for _, s in cars] if textures else None)


def read_pack(path: Path) -> tuple[dict, list[bytes]]:
    """A written file's header and each car's buffers (for tests and checks), version 2 or 3."""
    raw = Path(path).read_bytes()
    if raw[:8] not in (MAGIC, MAGIC_V3):
        raise ValueError(f"{path} is not a version 2 or 3 car file")
    (n,) = struct.unpack_from("<I", raw, 8)
    header = json.loads(raw[12 : 12 + n])
    return header, [gzip.decompress(raw[c["dataAt"] : c["dataAt"] + c["dataBytes"]]) for c in header["cars"]]


def uv_faces(s: Shape) -> dict[int, np.ndarray]:
    """Per material its faces' texture coordinates on the finest level, (n, 3, 2)."""
    out: dict[int, list[np.ndarray]] = {}
    for part in s.lods[0].parts:
        for p in part.pieces:
            if p.uvs is None:
                continue
            at = 0
            for mat, n in p.groups:
                out.setdefault(mat, []).append(p.uvs[p.faces[at : at + n]])
                at += n
    return {k: np.concatenate(v) for k, v in out.items()}


def dress(car: Car, s: Shape, log=print) -> None:
    """The car's default skin on its materials (images and surface values), in place."""
    from . import carskins

    source = carskins.Source(carskins.skin_folder(car.folder))
    s.images = carskins.dress(s.materials, s.sources, s.shares(), source, uv_faces=uv_faces(s))
    if source.failed:
        log(f"  {car.id}: {len(source.failed)} textures could not be read ({', '.join(sorted(set(source.failed))[:3])})")


def read_shape(car: Car) -> tuple[Shape | None, str]:
    """A car's shape from its levels of detail, or None and why not."""
    why = "no model file" if any(car.folder.iterdir()) else "not installed (its folder is empty)"
    levels: list[tuple[kn5.Model, float | None]] = []
    for f, distance in car.lod_files():
        if not kn5.is_plain(f):
            why = f"{f.name} is not a plain model file"
            continue
        try:
            levels.append((kn5.read(f, keep=True), distance))
        except kn5.Unreadable as e:
            why = f"{f.name}: {e}"
    # The finest level gives the car's axes; when it cannot, the next readable one does.
    s = None
    while levels and s is None:
        s = shape(levels)
        if s is None:
            why = "no model file with four wheel nodes"
            levels = levels[1:]
    if s is None:
        for f in car.model_files():
            if any(f == p for p, _ in car.lod_files()) or not kn5.is_plain(f):
                continue
            try:
                s = shape([(kn5.read(f, keep=True), None)])
            except kn5.Unreadable:
                continue
            if s is not None:
                break
    return s, why


def build_pack(install: Path, out: Path, *, only: list[str] | None = None, textures: bool = True, log=print) -> dict:
    """Every car's levels of detail into one car file (version 3 with `textures`, else 2); returns counts and the cars skipped, with why."""
    done: list[tuple[Car, Shape]] = []
    skipped: dict[str, str] = {}
    for car in all_cars(install):
        if only and car.id not in only:
            continue
        s, why = read_shape(car)
        if s is None:
            skipped[car.id] = why
            log(f"  {car.id}: skipped, {why}")
            continue
        if textures:
            dress(car, s, log)
        # The models' bytes are not needed once the images are made.
        s.sources = []
        done.append((car, s))
        images = sum(len(i["data"]) for i in s.images)
        log(f"  {car.id}: {len(s.lods)} levels, finest {sum(p.faces for p in s.lods[0].parts):,} triangles"
            + (f", {len(s.images)} images ({images / 1e6:.1f} MB)" if textures else ""))
    size = pack(done, out, textures=textures) if done else 0
    if done:
        log(f"wrote {out} ({size} bytes): {len(done)} cars, {len(skipped)} skipped")
    return {"cars": len(done), "skipped": skipped, "bytes": size}
