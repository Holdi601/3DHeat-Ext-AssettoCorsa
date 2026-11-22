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
    "line:racing": (0.10, 0.75, 0.95, 1.0),
    "line:pit": (0.95, 0.75, 0.15, 1.0),
    "marker:start-finish": (1.0, 1.0, 1.0, 1.0),
    "marker:sector": (0.95, 0.85, 0.20, 1.0),
}
PHYSICAL = re.compile(r"^(\d+)([A-Z][A-Z_]*)")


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
    m = PHYSICAL.match(mesh_name.upper())
    if not m:
        return None
    word = m.group(2)
    key = next((k for k in sorted(keys, key=len, reverse=True) if word.startswith(k)), None)
    probe = key or word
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


def build(layout: Layout, *, scenery: bool = False, budget: int = 4_000_000, log=print) -> Course:
    keys = surface_keys(layout)
    groups: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {}
    dummies: dict[str, tuple[float, float, float]] = {}
    skipped: list[str] = []
    triangles = 0
    for path, offset in layout.models():
        try:
            model = kn5.read(path)
        except kn5.Unreadable as e:
            skipped.append(f"{path.name}: {e}")
            log(f"  skipped {path.name}: not a plain model file ({e})")
            continue
        shift = np.asarray(offset, dtype=np.float64)
        for d in model.dummies:
            if d.name.startswith("AC_"):
                dummies[d.name] = tuple(float(v) for v in np.asarray(d.position) + shift)  # type: ignore[assignment]
        for mesh in model.meshes:
            part = category(mesh.name, keys)
            if part is None:
                if not scenery or not mesh.visible:
                    continue
                part = "scenery:objects"
            if triangles + len(mesh.indices) > budget and part == "scenery:objects":
                continue
            triangles += len(mesh.indices)
            groups.setdefault(part, []).append((mesh.world_positions() + shift, mesh.indices))
    parts = []
    for name, pieces in sorted(groups.items()):
        pos, tri, base = [], [], 0
        for p, t in pieces:
            pos.append(p)
            tri.append(t + base)
            base += len(p)
        parts.append(glb.Part(name, np.concatenate(pos), np.concatenate(tri), COLOUR.get(name, (0.6, 0.6, 0.6, 1.0))))

    info: dict = {
        "format": "heat3d-ac-track",
        "version": 1,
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
    info["parts"] = {p.name: int(len(p.triangles)) for p in parts}
    if skipped:
        info["skipped"] = skipped
    return Course(parts, info, skipped)


def _r(a: np.ndarray, digits: int = 3) -> list[float]:
    return [round(float(v), digits) for v in a]


def write(layout: Layout, out_dir: Path, *, scenery: bool = False, budget: int = 4_000_000, log=print) -> list[Path]:
    """The course of one layout: `<id>.glb` and `<id>.course.json`. Nothing is written when no model could be read."""
    course = build(layout, scenery=scenery, budget=budget, log=log)
    if not any(p.name.startswith(("ground:", "structure:", "scenery:")) for p in course.parts):
        raise kn5.Unreadable("; ".join(course.skipped) or "no model with a physical surface")
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = layout.id.replace("@", "__")
    model = out_dir / f"{stem}.glb"
    size = glb.write(model, course.parts, extras={"game": "assetto-corsa", "track": layout.track, "layout": layout.layout, "name": layout.title})
    info = out_dir / f"{stem}.course.json"
    info.write_text(json.dumps(course.info, separators=(",", ":")), encoding="utf-8")
    log(f"wrote {model.name} ({size} bytes) and {info.name}")
    return [model, info]
