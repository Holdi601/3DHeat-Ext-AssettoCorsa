"""
The standalone app's description of this tool (app/spec.py): the Assetto Corsa
install it reads, its track layouts as the maps the app keeps current (new,
changed and outdated ones are found by the manifest, mods included), and the
car file, the catalogue and the replays as tasks. `python -m
heat3d_ext_ac.standalone_spec` runs the app from a checkout; the release
executables run the same.
"""

from __future__ import annotations

from pathlib import Path

from . import __version__
from .app.spec import Check, GameSpec, Input, MapSource, Replays, Spec, Task, game_folders

TOOL = "heat3d-ac"
#: Courses made by an older version than this are `outdated` (bump when the output changes).
#: 0.5.0: every visible mesh with its base-colour texture (course format 2).
#: 0.6.3: layered ground in its layers (16-bit masks read), no white ground.
OUTPUT_VERSION = "0.6.3"


def _find(given: str | None) -> Path | None:
    from .install import find

    return find("ac", given)


def _build(install: Path) -> str | None:
    # The game writes no version file of its own that is plain to read; the
    # Steam build is in the library's manifest, which is not the game's.
    return None


def _maps(install: Path) -> list[MapSource]:
    from .track import all_layouts

    out = []
    for lay in all_layouts(install):
        note = " ".join(x for x in (lay.origin, str(lay.ui.get("country") or ""), lay.layout) if x)
        out.append(MapSource(lay.id, lay.title, lay.sources(), note=note))
    return out


def _extract(install: Path, source: MapSource, out: Path, log) -> list[Path]:
    from .track import find_layout, write

    track, _, layout = source.id.partition("@")
    lay = find_layout(install, track, layout)
    if lay is None:
        raise FileNotFoundError(f"{source.id} is no longer in {install}")
    return write(lay, out / "courses", log=log)


def _existing(out: Path, source: MapSource) -> list[Path]:
    stem = source.id.replace("@", "__")
    return [p for p in (out / "courses" / f"{stem}.glb", out / "courses" / f"{stem}.course.json") if p.is_file()]


def _install_args() -> list[str]:
    p = game_folders(SPEC).get("ac")
    return ["--install", str(p)] if p else []


def _checks(found: dict, levels: Path) -> list[Check]:
    install = found.get("ac")
    if install is None:
        return []
    tracks = install / "content" / "tracks"
    cars = install / "content" / "cars"
    return [
        Check("tracks", "Tracks folder", tracks.is_dir(), str(tracks)),
        Check("cars", "Cars folder", cars.is_dir(), str(cars)),
    ]


SPEC = Spec(
    id="heat3d-assettocorsa",
    name="3DHeat Assetto Corsa",
    repo="Holdi601/3DHeat-Ext-AssettoCorsa",
    version=__version__,
    tools={TOOL: "heat3d_ext_ac.cli:main"},
    default_tool=TOOL,
    description="Assetto Corsa tracks as 3DHeat courses, every car's shape, the catalogue, and replays as sessions",
    module="heat3d_ext_ac.standalone_spec",
    games=[GameSpec(
        key="ac", label="Assetto Corsa", find=_find, subdir="assetto-corsa", build=_build,
        maps=_maps, extract=_extract, existing_outputs=_existing, output_version=OUTPUT_VERSION,
        platforms=("windows-x64", "linux-x64"),
    )],
    checks=_checks,
    tasks=[
        Task(
            "course", "Course of a lap's track",
            [Input("lap", "A recorded lap or session file (its track and layout)", "file")],
            lambda v, levels: [TOOL, "course", v["lap"], "-o", str(levels / "assetto-corsa" / "courses"), *_install_args()],
            help="the track layout the lap was driven on, with its racing line, pit lane and timing lines",
        ),
        Task(
            "cars", "Car file",
            [],
            lambda v, levels: [TOOL, "cars", "-o", str(levels / "assetto-corsa" / "assetto-corsa.h3dcars"), *_install_args()],
            help="every car in its own shape and size, for the Race tab (stays on this machine)",
        ),
        Task(
            "catalogue", "Catalogue",
            [],
            lambda v, levels: [TOOL, "catalogue", "-o", str(levels / "assetto-corsa" / "catalogue.json"), *_install_args()],
            help="the cars' class, power, weight and drivetrain; the tracks' layouts and lengths",
        ),
        Task(
            "convert", "Convert replays",
            [Input("replays", "A replay or a folder of replays", "folder")],
            lambda v, levels: [TOOL, "convert", v["replays"], "-o", str(levels / "assetto-corsa" / "sessions"), *_install_args()],
            help="each replay into one session file with every car",
        ),
    ],
    # `heat3d-assettocorsa convert <replay> -o <out>`, as the 3DHeat Library runs every replay reader.
    replays=Replays(
        game="assetto-corsa", extensions=(".acreplay",),
        convert=lambda replay, out: [TOOL, "convert", str(replay), "-o", str(out), *_install_args()],
    ),
    min_free_gb=2.0,
    notice="Not affiliated with or endorsed by the makers or publishers of Assetto Corsa.",
)

if __name__ == "__main__":
    from .app.entry import main
    from .update import apply

    raise SystemExit(main(SPEC, apply_source=apply))
