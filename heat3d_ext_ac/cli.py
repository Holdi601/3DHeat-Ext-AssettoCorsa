"""
heat3d-ac: Assetto Corsa tracks, cars and replays from your own install, for 3DHeat.

    heat3d-ac games [--json]                         which of the three games are installed, and what each allows
    heat3d-ac tracks [--json]                        every track and layout, the game's and mods'
    heat3d-ac course <lap|session|track[@layout]>    a track layout as a course (.glb + .course.json)
    heat3d-ac cars -o cars.h3dcars                   every car in its own shape, for the Race tab
    heat3d-ac catalogue [--json] [-o file]           the cars' cards and the tracks' lengths and layouts
    heat3d-ac replays                                the replays in your Documents folder
    heat3d-ac convert <replay|folder> [-o out]       replays into heat3d-session files
    heat3d-ac check-lap <lap|session ...>            how much of each lap lies on the track's road

Exit status: 0 done; 1 reading or writing failed; 2 nothing found (no install,
no such track or replay; the message says which).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__

TOOL = "heat3d-ac"


def _install(given: str | None, game: str = "ac") -> Path | None:
    from .install import NAMES, find

    p = find(game, given)
    if p is None:
        where = f"in {given}" if given else "in any Steam library"
        print(f"{NAMES[game]} is not installed {where}; name its folder with --install", file=sys.stderr)
    return p


def _levels() -> Path:
    env = os.environ.get("HEAT3D_LEVELS")
    return Path(env) / "assetto-corsa" if env else Path(".")


def cmd_games(a) -> int:
    from .install import NAMES, find, replay_folders

    rows = []
    # ACC and AC EVO have tools of their own (3DHeat-Ext-ACC, 3DHeat-Ext-ACEvo).
    p = find("ac", a.install)
    rows.append({"game": "ac", "name": NAMES["ac"], "install": str(p) if p else None})
    replays = [str(p) for p in replay_folders("ac")]
    if a.json:
        print(json.dumps({"games": rows, "replayFolders": replays}, indent=1))
        return 0
    for r in rows:
        print(f"{r['name']:28s} {r['install'] or 'not installed'}")
    for p in replays:
        print(f"replays: {p}")
    return 0


def cmd_tracks(a) -> int:
    from .track import all_layouts

    install = _install(a.install)
    if install is None:
        return 2
    layouts = all_layouts(install)
    rows = [{"id": l.id, "track": l.track, "layout": l.layout, "name": l.title, "origin": l.origin,
             "length": l.length(), "pitboxes": l.ui.get("pitboxes"), "country": l.ui.get("country")} for l in layouts]
    if a.json:
        print(json.dumps(rows, indent=1))
    else:
        for r in rows:
            length = f"{r['length'] / 1000:.2f} km" if r["length"] else ""
            print(f"{r['id']:48s} {r['origin']:4s} {length:>9s}  {r['name']}")
        print(f"{len(rows)} layouts of {len({r['track'] for r in rows})} tracks ({sum(r['origin'] == 'mod' for r in rows)} from mods)")
    return 0


def _lap_names(path: Path) -> tuple[str | None, str | None, list[tuple[float, float]]]:
    """A lap or session file's track, layout and a few of its positions."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    laps = doc.get("laps") if doc.get("format") == "heat3d-session" else [doc]
    pts = []
    for lap in laps or []:
        ch = lap.get("channels", {})
        xs, zs = ch.get("x") or [], ch.get("z") or []
        step = max(1, len(xs) // 200)
        pts += [(x, z) for x, z in zip(xs[::step], zs[::step]) if x is not None and z is not None]
    return doc.get("track"), doc.get("layout"), pts


def _closest_layout(candidates, pts):
    """The layout whose racing line the lap's positions lie nearest to."""
    import numpy as np

    from . import ai

    best, best_d = None, float("inf")
    if not pts:
        return candidates[0] if candidates else None
    p = np.asarray(pts)
    for lay in candidates:
        f = lay.folder / "ai" / "fast_lane.ai"
        if not f.is_file():
            continue
        try:
            line = ai.read(f).positions[:, [0, 2]][::4]
        except ai.Unreadable:
            continue
        d = np.sqrt(((p[:, None, :] - line[None, :, :]) ** 2).sum(-1)).min(axis=1).mean()
        if d < best_d:
            best, best_d = lay, d
    return best or (candidates[0] if candidates else None)


def cmd_course(a) -> int:
    from . import kn5
    from .track import find_layout, layouts_of, write

    install = _install(a.install)
    if install is None:
        return 2
    target = a.target
    if target.lower().endswith(".json") and Path(target).is_file():
        track, layout, pts = _lap_names(Path(target))
        if not track:
            print(f"{target} names no track", file=sys.stderr)
            return 2
        lay = find_layout(install, track, layout) if layout else None
        if lay is None:
            root = install / "content" / "tracks" / track
            lay = _closest_layout(layouts_of(root), pts) if root.is_dir() else None
    else:
        track, _, layout = target.partition("@")
        lay = find_layout(install, track, layout)
    if lay is None:
        print(f"no track {target} in {install / 'content' / 'tracks'}; `{TOOL} tracks` lists them", file=sys.stderr)
        return 2
    out = Path(a.out) if a.out else _levels() / "courses"
    if out.suffix.lower() == ".glb":
        out = out.parent
    try:
        write(lay, out, scenery=not a.no_scenery, budget=a.detail_budget, textures=not a.no_textures, lod_steps=not a.no_lod_steps)
    except kn5.Unreadable as e:
        print(f"{lay.id}: {e}", file=sys.stderr)
        return 1
    return 0


def cmd_cars(a) -> int:
    from .cars import build_pack

    install = _install(a.install)
    if install is None:
        return 2
    out = Path(a.out or (_levels() / "assetto-corsa.h3dcars"))
    res = build_pack(install, out, only=a.only, textures=not a.no_textures)
    if not res["cars"]:
        print("no car with a plain model file and four wheel nodes", file=sys.stderr)
        return 2
    return 0


def cmd_catalogue(a) -> int:
    from .cars import all_cars
    from .track import all_layouts

    install = _install(a.install)
    if install is None:
        return 2
    doc = {
        "format": "heat3d-ac-catalogue",
        "version": 1,
        "extractor": __version__,
        "cars": [c.card() for c in all_cars(install)],
        "tracks": [],
    }
    by_track: dict[str, dict] = {}
    for l in all_layouts(install):
        t = by_track.setdefault(l.track, {"id": l.track, "origin": l.origin, "layouts": []})
        t["layouts"].append({k: v for k, v in {"layout": l.layout, "name": l.title, "length": l.length(), "pitboxes": l.ui.get("pitboxes"),
                                                 "country": l.ui.get("country")}.items() if v not in (None, "")})
    doc["tracks"] = list(by_track.values())
    text = json.dumps(doc, indent=1, ensure_ascii=False)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(f"wrote {a.out}: {len(doc['cars'])} cars, {len(doc['tracks'])} tracks")
    elif a.json:
        print(text)
    else:
        for c in doc["cars"]:
            power = f"{c['powerBhp']:.0f} bhp" if c.get("powerBhp") else ""
            weight = f"{c['weightKg']:.0f} kg" if c.get("weightKg") else ""
            print(f"{c['id']:36s} {c.get('class', ''):8s} {power:>9s} {weight:>8s} {c.get('drivetrain', ''):4s} {c['name']}")
        print(f"{len(doc['cars'])} cars, {len(doc['tracks'])} tracks")
    return 0


def cmd_replays(a) -> int:
    from .install import replay_folders
    from .replay import is_replay

    folders = [Path(a.folder)] if a.folder else replay_folders("ac")
    found = [p for d in folders for p in sorted(d.rglob("*")) if p.is_file() and is_replay(p)]
    for p in found:
        print(f"{p}  ({p.stat().st_size // 1024} KB)")
    if not found:
        print("no Assetto Corsa replays found" + (f" in {folders[0]}" if folders else " (no Documents/Assetto Corsa/replay folder)"), file=sys.stderr)
        return 2
    return 0


def cmd_convert(a) -> int:
    from .install import find
    from .replay import Unreadable, convert, is_replay

    src = Path(a.replay)
    files = [p for p in sorted(src.rglob("*")) if p.is_file() and is_replay(p)] if src.is_dir() else [src]
    if not files or not files[0].is_file():
        print(f"no replay at {src}", file=sys.stderr)
        return 2
    install = find("ac", a.install)
    out = Path(a.out) if a.out else Path(".")
    failed = 0
    for f in files:
        try:
            target = out if (len(files) > 1 or out.suffix.lower() != ".json") else out
            convert(f, target, install=install)
        except (Unreadable, OSError) as e:
            failed += 1
            print(f"{f.name}: {e}", file=sys.stderr)
    return 1 if failed else 0


def cmd_check_lap(a) -> int:
    from . import kn5
    from .onroad import Road, check, road_triangles, set_height
    from .track import find_layout

    install = _install(a.install)
    if install is None:
        return 2
    roads: dict[str, Road] = {}
    low = 0
    for f in a.files:
        doc = json.loads(Path(f).read_text(encoding="utf-8"))
        track, _, named = (a.track or "").partition("@")
        track, layout = track or doc.get("track") or "", named or doc.get("layout") or ""
        lay = find_layout(install, track, layout)
        if lay is None:
            print(f"{f}: no track {track}{'@' + layout if layout else ''} in the install", file=sys.stderr)
            return 2
        if lay.id not in roads:
            try:
                roads[lay.id] = Road(road_triangles(lay))
            except kn5.Unreadable as e:
                print(f"{lay.id}: {e}", file=sys.stderr)
                return 1
        if a.set_height and set_height(doc, roads[lay.id]):
            Path(f).write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
            print(f"{Path(f).name}: height taken from the road where the file had none")
        for r in check(doc, roads[lay.id]):
            if not r.lap.get("complete", True):
                continue
            bad = r.on < a.least
            low += bad
            print(f"{'LOW' if bad else 'ok '} {r.on:5.1f} % on the road, centre {r.above:.2f} m above it: {Path(f).name} lap {r.lap.get('number', '')}")
    return 1 if low else 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=TOOL, description="Assetto Corsa tracks, cars and replays from your own install, for 3DHeat.")
    p.add_argument("--version", action="version", version=f"{TOOL} {__version__}")
    sub = p.add_subparsers(dest="verb", required=True)

    def install_arg(q):
        q.add_argument("--install", default=None, help="the game's folder, when it is in no Steam library")

    q = sub.add_parser("games", help="whether Assetto Corsa is installed, and its replay folder")
    install_arg(q)
    q.add_argument("--json", action="store_true")
    q.set_defaults(run=cmd_games)

    q = sub.add_parser("tracks", help="every track and layout in the install, the game's and mods'")
    install_arg(q)
    q.add_argument("--json", action="store_true")
    q.set_defaults(run=cmd_tracks)

    q = sub.add_parser("course", help="a track layout as a 3DHeat course")
    q.add_argument("target", help="a lap or session file (its track and layout), or a track id, with @layout for one layout")
    q.add_argument("-o", "--out", default=None, help="the folder to write into (default: $HEAT3D_LEVELS/assetto-corsa/courses, else here)")
    install_arg(q)
    q.add_argument("--no-lod-steps", action="store_true", help="keep the course as one mesh (default: its structures in cells with simplified shapes for the distance, so 3DHeat's Level detail has steps; Full stays the course as written)")
    q.add_argument("--no-scenery", action="store_true",
                   help="only the physical surfaces (road, kerbs, grass, walls), not everything else the game draws")
    q.add_argument("--scenery", action="store_true", help=argparse.SUPPRESS)  # the default since 0.5.0
    q.add_argument("--no-textures", action="store_true", help="flat colours, no textures (a smaller file)")
    q.add_argument("--detail-budget", type=int, default=4_000_000, help="a ceiling on the scenery's triangles (default 4,000,000)")
    q.set_defaults(run=cmd_course)

    q = sub.add_parser("cars", help="every car in its own shape and size, as a car file for the Race tab")
    q.add_argument("-o", "--out", default=None, help="the .h3dcars file (default: $HEAT3D_LEVELS/assetto-corsa/assetto-corsa.h3dcars)")
    q.add_argument("--only", nargs="*", default=None, help="only these car ids")
    q.add_argument("--no-textures", action="store_true",
                   help="shapes and flat colours only, no skins (a smaller file, version 2 as before 0.6.0)")
    install_arg(q)
    q.set_defaults(run=cmd_cars)

    q = sub.add_parser("catalogue", help="the cars' cards and the tracks' layouts")
    q.add_argument("--json", action="store_true")
    q.add_argument("-o", "--out", default=None, help="write the catalogue to this JSON file")
    install_arg(q)
    q.set_defaults(run=cmd_catalogue)

    q = sub.add_parser("check-lap", help="how much of each complete lap lies on the track's road")
    q.add_argument("files", nargs="+", help="lap or session files")
    q.add_argument("--track", default=None, help="the track, with @layout, where the file does not name it as the game does")
    q.add_argument("--least", type=float, default=98.0, help="percent below which the exit status is 1 (default 98)")
    q.add_argument("--set-height", action="store_true",
                   help="laps recorded without a height get the road's under them, written back into the file")
    install_arg(q)
    q.set_defaults(run=cmd_check_lap)

    q = sub.add_parser("replays", help="the Assetto Corsa replays in your Documents folder")
    q.add_argument("folder", nargs="?", default=None)
    q.set_defaults(run=cmd_replays)

    q = sub.add_parser("convert", help="replays into heat3d-session files (one per replay)")
    q.add_argument("replay", help="a replay, or a folder of them")
    q.add_argument("-o", "--out", default=None, help="a folder, or a .json file for one replay")
    install_arg(q)
    q.set_defaults(run=cmd_convert)

    return p


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] not in ("-h", "--help", "--version") and not argv[0].startswith("-"):
        try:
            from .update import startup

            startup("heat3d_ext_ac")
        except Exception:
            pass
    a = parser().parse_args(argv)
    try:
        return a.run(a)
    except KeyboardInterrupt:
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
