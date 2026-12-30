"""
Assetto Corsa tracks, from the user's own install: every track in
`content/tracks` (the game's and the mods alike) and its layouts, and a track
layout as a 3DHeat course.

A track is a folder: its models (`<track>.kn5`, or the files `models.ini` /
`models_<layout>.ini` list), and per layout an `ai` folder (the racing line,
`fast_lane.ai`, and the pit lane, `pit_lane.ai`), a `data` folder
(`surfaces.ini` names the physical surfaces) and `ui/<layout>/ui_track.json`
(name, length, pit boxes, country). A track with one layout keeps `ai`, `data`
and `ui/ui_track.json` at its top.

The models carry the timing: dummies named `AC_START_<n>` (the grid),
`AC_PIT_<n>` (the pit boxes), `AC_HOTLAP_START_0`, `AC_TIME_<n>_L` / `_R` (gate
0 is the start and finish line, the others the sector lines) and for
point-to-point layouts `AC_AB_START_*` / `AC_AB_FINISH_*`.

The course is written in the game's own world coordinates, the frame the
shared-memory telemetry and the replays use, so a lap drawn over it needs no
transform.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import __version__, ai, glb, kn5
from . import textures as T
from .install import read_ini, read_json

#: Tracks the game itself ships without the `ks_` prefix.
KUNOS_PLAIN = {"imola", "magione", "monza", "mugello", "spa", "silverstone", "silverstone-international",
               "trento-bondone", "drag", "drift", "vallelunga"}

#: What a physical surface's key is drawn as.
CATEGORY = [
    (re.compile(r"KERB|CURB|RUMBLE"), "ground:kerbs"),
    (re.compile(r"WALL|BARRIER|GUARD|FENCE|TYRE|TIRE|ARMCO"), "structure:barriers"),
    (re.compile(r"SAND|GRAVEL|DIRT"), "ground:sand"),
    (re.compile(r"GRASS|GROUND|TERRAIN|OFF"), "ground:terrain"),
    (re.compile(r"ROAD|ASPHALT|TARMAC|PIT|CONCRETE|TRACK|BRIDGE"), "ground:road"),
]
COLOUR = {
    "ground:road": (0.30, 0.31, 0.33, 1.0),
    "ground:kerbs": (0.78, 0.25, 0.22, 1.0),
    "ground:terrain": (0.30, 0.45, 0.24, 1.0),
    "ground:sand": (0.76, 0.67, 0.47, 1.0),
    "structure:barriers": (0.72, 0.72, 0.70, 1.0),
    "scenery:objects": (0.55, 0.55, 0.52, 1.0),
    "structure:objects": (0.55, 0.55, 0.52, 1.0),
    "structure:trees": (0.16, 0.30, 0.12, 1.0),
    "ground:surface": (0.34, 0.40, 0.28, 1.0),
    "line:racing": (0.10, 0.75, 0.95, 1.0),
    "line:pit": (0.95, 0.75, 0.15, 1.0),
    "marker:start-finish": (1.0, 1.0, 1.0, 1.0),
    "marker:sector": (0.95, 0.85, 0.20, 1.0),
}
#: The course file's version: 2 draws every visible mesh with its texture, the physics meshes as `nav:` parts.
FORMAT_VERSION = 2
PHYSICAL = re.compile(r"^(\d+)([A-Z].*)")


@dataclass
class Layout:
    track: str
    layout: str
    folder: Path  # where `ai` and `data` are
    root: Path  # the track's folder
    ui: dict = field(default_factory=dict)

    @property
    def id(self) -> str:
        return f"{self.track}@{self.layout}" if self.layout else self.track

    @property
    def title(self) -> str:
        name = str(self.ui.get("name") or "").strip()
        return name or (f"{self.track} {self.layout}".strip())

    @property
    def origin(self) -> str:
        author = str(self.ui.get("author") or "")
        return "game" if self.track.startswith("ks_") or self.track in KUNOS_PLAIN or "kunos" in author.lower() else "mod"

    def models(self) -> list[tuple[Path, tuple[float, float, float]]]:
        """The model files and where each is placed."""
        for name in ([f"models_{self.layout}.ini"] if self.layout else []) + ["models.ini"]:
            ini = self.root / name
            if ini.is_file():
                out = []
                for sec, kv in read_ini(ini).items():
                    if sec.upper().startswith("MODEL") and kv.get("FILE"):
                        p = self.root / kv["FILE"]
                        pos = tuple(float(v) for v in (kv.get("POSITION", "0,0,0").split(",") + ["0", "0", "0"])[:3])
                        if p.is_file():
                            out.append((p, pos))
                if out:
                    return out  # type: ignore[return-value]
        main = self.root / f"{self.track}.kn5"
        if main.is_file():
            return [(main, (0.0, 0.0, 0.0))]
        return [(p, (0.0, 0.0, 0.0)) for p in sorted(self.root.glob("*.kn5"))]

    def sources(self) -> list[Path]:
        files = [p for p, _ in self.models()]
        for rel in ("ai/fast_lane.ai", "ai/pit_lane.ai", "data/surfaces.ini"):
            if (self.folder / rel).is_file():
                files.append(self.folder / rel)
        ui = self.ui_path()
        if ui:
            files.append(ui)
        return files

    def ui_path(self) -> Path | None:
        p = self.root / "ui" / self.layout / "ui_track.json" if self.layout else self.root / "ui" / "ui_track.json"
        return p if p.is_file() else None

    def length(self) -> float | None:
        """The length the track's own card gives, in metres."""
        raw = str(self.ui.get("length") or "")
        m = re.search(r"([\d.,]+)\s*(km|m)?", raw.replace(" ", ""))
        if not m:
            return None
        try:
            value = float(m.group(1).replace(",", "."))
        except ValueError:
            return None
        if (m.group(2) or "").lower() == "km" or value < 50:
            value *= 1000
        return value


def layouts_of(root: Path) -> list[Layout]:
    """A track folder's layouts (one, named "", for a track with a single layout)."""
    track = root.name
    found = []
    ui = root / "ui"
    if ui.is_dir():
        for sub in sorted(p for p in ui.iterdir() if p.is_dir()):
            if (sub / "ui_track.json").is_file() and (root / sub.name).is_dir():
                found.append(Layout(track, sub.name, root / sub.name, root, read_json(sub / "ui_track.json")))
    if not found and ((root / "ai").is_dir() or (root / "data").is_dir() or list(root.glob("*.kn5"))):
        single = ui / "ui_track.json"
        found.append(Layout(track, "", root, root, read_json(single) if single.is_file() else {}))
    return found


def all_layouts(install: Path) -> list[Layout]:
    tracks = install / "content" / "tracks"
    if not tracks.is_dir():
        return []
    out = []
    for root in sorted(p for p in tracks.iterdir() if p.is_dir()):
        out += layouts_of(root)
    return out


def find_layout(install: Path, track: str, layout: str | None = "") -> Layout | None:
    """A layout by the names the telemetry gives (`ks_nurburgring`, `layout_gp_a`)."""
    root = install / "content" / "tracks" / track
    if not root.is_dir():
        # The track's name as its card gives it, or another case.
        for cand in (install / "content" / "tracks").glob("*"):
            if cand.name.lower() == track.lower():
                root = cand
                break
        else:
            return None
    found = layouts_of(root)
    for lay in found:
        if lay.layout == (layout or ""):
            return lay
    return found[0] if found and not layout else None


def surface_keys(layout: Layout) -> dict[str, dict[str, str]]:
    ini = layout.folder / "data" / "surfaces.ini"
    out = {}
    for sec, kv in read_ini(ini).items():
        if kv.get("KEY"):
            out[kv["KEY"].upper()] = kv
    return out


def category(mesh_name: str, keys: dict[str, dict[str, str]]) -> str | None:
    """A mesh's part of the course; None for a mesh that is no physical surface (scenery)."""
    name = mesh_name.upper()
    # A number, then one of the keys of surfaces.ini - which hold dashes and digits too (`TRM-BRC`, `3DIMP`).
    key = next((k for k in sorted(keys, key=len, reverse=True) if re.match(r"\d+" + re.escape(k), name)), None)
    m = PHYSICAL.match(name)
    if not key and not m:
        return None
    probe = key or re.match(r"[A-Z_]+", m.group(2)).group()  # type: ignore[union-attr]
    for pattern, name in CATEGORY:
        if pattern.search(probe):
            return name
    if key and keys[key].get("IS_VALID_TRACK") == "1":
        return "ground:road"
    return "ground:terrain" if key else None


@dataclass
class Course:
    parts: list[glb.Part]
    info: dict
    skipped: list[str]
    images: list[tuple[bytes, str]] = field(default_factory=list)


#: Shaders drawn as ground when a visible mesh is not a physical surface (the
#: painted asphalt, grass and sand the game layers over its physics meshes).
GROUND_SHADERS = re.compile(r"^ksMultilayer|^ksTerrain", re.I)
TREE = re.compile(r"tree|bush|forest|foliage|hedge|alberi|pine", re.I)


def scenery_part(mesh: kn5.Mesh, material: kn5.Material | None) -> str:
    """What a visible mesh that is no physical surface is drawn as."""
    shader = material.shader if material else ""
    words = f"{mesh.name} {material.name if material else ''} {' '.join(material.textures.values()) if material else ''}"
    if shader == "ksTree" or TREE.search(words) and shader in ("ksPerPixelAT", "ksTree"):
        return "structure:trees"
    if GROUND_SHADERS.search(shader):
        return "ground:surface"
    return "structure:objects"


def build(layout: Layout, *, scenery: bool = True, budget: int = 4_000_000, textures: bool = True, log=print) -> Course:
    """
    A layout as a course. With `scenery` (the default) every mesh the game draws
    is drawn, with its base-colour texture: the painted road, grass, buildings,
    stands, trees, fences, crowds. The physics meshes, which the game does not
    draw, are kept as `nav:<surface>` parts (picked, not drawn). Without
    `scenery`, only the physical surfaces are written, drawn.
    """
    keys = surface_keys(layout)
    skins = layout.root / "skins" / "default"
    shelf = T.Shelf(skins if skins.is_dir() else None)
    #: (part, model file, material) -> pieces (positions, normals, uvs, triangles)
    groups: dict[tuple[str, int, int], list] = {}
    looks: dict[tuple[int, int], T.Look] = {}
    names: dict[tuple[int, int], str] = {}
    dummies: dict[str, tuple[float, float, float]] = {}
    skipped: list[str] = []
    triangles = 0
    left_out = {"grass": 0, "far": 0, "budget": 0, "clear": 0}
    for number, (path, offset) in enumerate(layout.models()):
        try:
            model = kn5.read(path, keep=textures)
        except kn5.Unreadable as e:
            skipped.append(f"{path.name}: {e}")
            log(f"  skipped {path.name}: not a plain model file ({e})")
            continue
        shift = np.asarray(offset, dtype=np.float64)
        if textures and scenery:
            shelf.find_grass(model)
        for d in model.dummies:
            if d.name.startswith("AC_"):
                dummies[d.name] = tuple(float(v) for v in np.asarray(d.position) + shift)  # type: ignore[assignment]
        for mesh in model.meshes:
            material = model.materials[mesh.material] if 0 <= mesh.material < len(model.materials) else None
            physical = category(mesh.name, keys)
            drawn = mesh.visible and mesh.renderable
            if not scenery:
                if physical is None:
                    continue
                part = physical
            elif physical is not None:
                part = physical if drawn else f"nav:{physical.split(':', 1)[1]}"
            else:
                if not drawn:
                    continue
                if material is not None and material.shader == "ksGrass":
                    left_out["grass"] += len(mesh.indices)
                    continue
                if mesh.lod_in > 0:
                    left_out["far"] += len(mesh.indices)
                    continue
                part = scenery_part(mesh, material)
                if triangles + len(mesh.indices) > budget:
                    left_out["budget"] += len(mesh.indices)
                    continue
            look_key = (number, mesh.material)
            if material is not None:
                names[look_key] = material.name
            if look_key not in looks:
                fallback = COLOUR.get(part, COLOUR["scenery:objects"])
                looks[look_key] = shelf.look(material, model, fallback) if (textures and material is not None and not part.startswith("nav:"))                     else T.Look(None, "OPAQUE", 0.5, fallback)
            if looks[look_key].skip and not part.startswith("nav:") and physical is None:
                left_out["clear"] += len(mesh.indices)
                continue
            triangles += len(mesh.indices)
            groups.setdefault((part, number, mesh.material), []).append(
                (mesh.world_positions() + shift, mesh.world_normals(), mesh.uvs, mesh.indices))
        shelf.forget()
        del model
    parts = []
    for (name, number, mat), pieces in sorted(groups.items(), key=lambda kv: kv[0]):
        look = looks[(number, mat)]
        if name.startswith("nav:") or look.image is None:
            look = T.Look(None, "OPAQUE", 0.5, look.colour if look.image is None and not name.startswith("nav:") else COLOUR.get(name, look.colour))
        pos, nor, uvs, tri, base = [], [], [], [], 0
        for p, n, uv, t in pieces:
            pos.append(p)
            nor.append(n if n is not None else np.full((len(p), 3), np.nan, dtype=np.float32))
            uvs.append(uv if uv is not None else np.zeros((len(p), 2), dtype=np.float32))
            tri.append(t + base)
            base += len(p)
        parts.append(glb.Part(name, np.concatenate(pos), np.concatenate(tri), look.colour, uvs=np.concatenate(uvs),
                              image=look.image, alpha=look.alpha, cutoff=look.cutoff, normals=np.concatenate(nor),
                              material=names.get((number, mat), "")))
    if any(left_out.values()):
        log("  left out: " + ", ".join(f"{v:,} triangles {k}" for k, v in left_out.items() if v))
    if shelf.failed:
        log(f"  {len(shelf.failed)} textures could not be read; drawn in flat colour: {', '.join(shelf.failed[:5])}")

    info: dict = {
        "format": "heat3d-ac-track",
        "version": FORMAT_VERSION,
        "game": "assetto-corsa",
        "track": layout.track,
        "layout": layout.layout,
        "name": layout.title,
        "origin": layout.origin,
        "extractor": __version__,
    }
    for key in ("country", "city", "pitboxes", "description", "tags", "geotags"):
        if layout.ui.get(key) not in (None, "", []):
            info[key] = layout.ui[key]
    length = layout.length()

    for kind, lane in (("racingLine", "fast_lane.ai"), ("pitLane", "pit_lane.ai")):
        p = layout.folder / "ai" / lane
        if not p.is_file():
            continue
        try:
            line = ai.read(p)
        except ai.Unreadable as e:
            skipped.append(f"{lane}: {e}")
            continue
        doc = {"x": _r(line.positions[:, 0]), "y": _r(line.positions[:, 1]), "z": _r(line.positions[:, 2]), "distance": _r(line.distance)}
        for k in ("speed", "gas", "brake", "sideLeft", "sideRight", "radius", "camber", "grade"):
            if k in line.extra:
                doc[k] = _r(line.extra[k])
        info[kind] = doc
        verts, tris = glb.ribbon(line.positions, 0.6 if kind == "racingLine" else 0.8)
        parts.append(glb.Part("line:racing" if kind == "racingLine" else "line:pit", verts, tris, COLOUR["line:racing" if kind == "racingLine" else "line:pit"]))
        if kind == "racingLine" and length is None and line.length > 0:
            length = line.length
    if length:
        info["length"] = round(length, 1)

    def gate(n: int | str) -> dict | None:
        left, right = dummies.get(f"AC_TIME_{n}_L"), dummies.get(f"AC_TIME_{n}_R")
        return {"left": list(left), "right": list(right)} if left and right else None

    gates = []
    for n in range(0, 64):
        g = gate(n)
        if g is None:
            if n > 0:
                break
            continue
        gates.append(dict(g, index=n))
    if gates:
        info["timing"] = gates
    for name, prefix in (("grid", "AC_START_"), ("pits", "AC_PIT_"), ("hotlapStart", "AC_HOTLAP_START_")):
        spots = sorted(((int(k[len(prefix):]), v) for k, v in dummies.items() if k.startswith(prefix) and k[len(prefix):].isdigit()))
        if spots:
            info[name] = [list(v) for _, v in spots]
    for name, base in (("abStart", "AC_AB_START"), ("abFinish", "AC_AB_FINISH")):
        left, right = dummies.get(f"{base}_L"), dummies.get(f"{base}_R")
        if left and right:
            info[name] = {"left": list(left), "right": list(right)}
    # The gates drawn across the track, the start and finish in white.
    for g in gates:
        a, b = np.asarray(g["left"]), np.asarray(g["right"])
        mid = np.array([a, b])
        verts, tris = glb.ribbon(mid, 1.0, lift=0.08)
        name = "marker:start-finish" if g["index"] == 0 else f"marker:sector {g['index']}"
        parts.append(glb.Part(name, verts, tris, COLOUR["marker:start-finish" if g["index"] == 0 else "marker:sector"]))
    info["parts"] = {}
    for p in parts:
        info["parts"][p.name] = info["parts"].get(p.name, 0) + int(len(p.triangles))
    if shelf.images:
        info["textures"] = len(shelf.images)
    if skipped:
        info["skipped"] = skipped
    return Course(parts, info, skipped, shelf.images)


def _r(a: np.ndarray, digits: int = 3) -> list[float]:
    return [round(float(v), digits) for v in a]


def write(layout: Layout, out_dir: Path, *, scenery: bool = True, budget: int = 4_000_000, textures: bool = True, log=print, lod_steps: bool = True) -> list[Path]:
    """The course of one layout: `<id>.glb` and `<id>.course.json`. Nothing is written when no model could be read."""
    course = build(layout, scenery=scenery, budget=budget, textures=textures, log=log)
    if not any(p.name.startswith(("ground:", "structure:", "scenery:")) for p in course.parts):
        raise kn5.Unreadable("; ".join(course.skipped) or "no model with a physical surface")
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = layout.id.replace("@", "__")
    model = out_dir / f"{stem}.glb"
    size = glb.write(model, course.parts, images=course.images,
                     extras={"game": "assetto-corsa", "track": layout.track, "layout": layout.layout, "name": layout.title,
                             "course_format": FORMAT_VERSION})
    info = out_dir / f"{stem}.course.json"
    info.write_text(json.dumps(course.info, separators=(",", ":")), encoding="utf-8")
    log(f"wrote {model.name} ({size} bytes) and {info.name}")
    if lod_steps:
        # Detail steps for 3DHeat (3DHeat-GameFiles lod-steps): structures in cells with simplified shapes, Full as written.
        from heat3d_gamefiles.lodcells import add_lod_steps

        st = add_lod_steps(model)
        log(f"detail steps left out: {st['skipped']}" if st.get("skipped") else f"detail steps: {st['cells']} cells, triangles by step {st['steps']}")
    return [model, info]
