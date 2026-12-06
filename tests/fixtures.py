"""A tiny made-up Assetto Corsa install: a two-layout track, a one-layout track, two cars. No game data."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from heat3d_ext_ac import ai, kn5


def translate(x, y, z):
    m = np.eye(4)
    m[3, :3] = (x, y, z)
    return list(m.flatten())


def grid(x0, x1, z0, z1, y=0.0, n=4):
    xs = np.linspace(x0, x1, n)
    zs = np.linspace(z0, z1, n)
    pos = [(x, y, z) for z in zs for x in xs]
    tri = []
    for j in range(n - 1):
        for i in range(n - 1):
            a = j * n + i
            tri += [(a, a + 1, a + n), (a + 1, a + n + 1, a + n)]
    return pos, tri


def ring(radius=100.0, n=400):
    return np.array([(radius * math.sin(2 * math.pi * k / n), 0.0, radius * (1 - math.cos(2 * math.pi * k / n))) for k in range(n)])


def make_track(root: Path, track: str, layouts: list[str]) -> None:
    folder = root / "content" / "tracks" / track
    folder.mkdir(parents=True)
    road = grid(-120, 120, -20, 220)
    kerb = grid(-2, 2, -1, 1, 0.02)
    wall = grid(-130, 130, 230, 231, 0.0)
    nodes = [
        ("mesh", "1ROAD_main", *road, 0),
        ("mesh", "2KERB_t1", *kerb, 0),
        ("mesh", "3WALL_out", *wall, 0),
        ("mesh", "tree_01", *grid(150, 160, 150, 160, 5.0), 0),
        ("dummy", "AC_START_0", translate(-5, 0, 0), []),
        ("dummy", "AC_START_1", translate(-12, 0, 2), []),
        ("dummy", "AC_PIT_0", translate(0, 0, -10), []),
        ("dummy", "AC_TIME_0_L", translate(0, 0, -8), []),
        ("dummy", "AC_TIME_0_R", translate(0, 0, 8), []),
        ("dummy", "AC_TIME_1_L", translate(100, 0, 100 - 8), []),
        ("dummy", "AC_TIME_1_R", translate(100, 0, 100 + 8), []),
    ]
    kn5.write(folder / f"{track}.kn5", nodes)
    (folder / "ui").mkdir()
    for lay in layouts:
        base = folder / lay if lay else folder
        (base / "ai").mkdir(parents=True, exist_ok=True)
        (base / "data").mkdir(parents=True, exist_ok=True)
        ai.write(base / "ai" / "fast_lane.ai", ring(100.0 if lay != "short" else 60.0))
        ai.write(base / "ai" / "pit_lane.ai", ring(90.0)[:50])
        (base / "data" / "surfaces.ini").write_text(
            "[SURFACE_0]\nKEY=ROAD\nIS_VALID_TRACK=1\n[SURFACE_1]\nKEY=KERB\nIS_VALID_TRACK=1\n[SURFACE_2]\nKEY=WALL\nIS_VALID_TRACK=0\n", encoding="utf-8")
        ui = folder / "ui" / lay if lay else folder / "ui"
        ui.mkdir(parents=True, exist_ok=True)
        # As some cards are: a byte-order mark, a stray comma.
        text = json.dumps({"name": f"Test Ring {lay}".strip(), "length": "628 m", "pitboxes": "12", "country": "Nowhere", "author": "someone"})
        (ui / "ui_track.json").write_bytes(b"\xef\xbb\xbf" + text[:-1].encode() + b',\n}')


def dds_dxt1(rgb565: int, blocks: int = 4) -> bytes:
    """A tiny DXT1 DDS whose every block has both end colours `rgb565`."""
    import struct

    head = bytearray(128)
    head[:4] = b"DDS "
    struct.pack_into("<I", head, 4, 124)
    struct.pack_into("<II", head, 12, 4, 4 * blocks)  # height, width
    head[84:88] = b"DXT1"
    return bytes(head) + struct.pack("<HHI", rgb565, rgb565, 0) * blocks


def make_car(root: Path, car: str, *, plain=True) -> None:
    folder = root / "content" / "cars" / car
    (folder / "ui").mkdir(parents=True)

    def nodes(detail: int):
        wheels = []
        # The car faces +z, its left wheels at +x, as a mirrored world would have them.
        for name, (x, z) in (("WHEEL_LF", (0.8, 1.3)), ("WHEEL_RF", (-0.8, 1.3)), ("WHEEL_LR", (0.8, -1.2)), ("WHEEL_RR", (-0.8, -1.2))):
            tyre = grid(-0.1, 0.1, -0.33, 0.33, 0.0, 2)
            tyre_pos = [(p[0], p[2], 0.0) for p in tyre[0]]  # a disc of 0.66 m standing up
            blur = ("mesh", f"RIM_BLUR_{name[-2:]}", tyre_pos, tyre[1], 2)
            wheels.append(("dummy", name, translate(x, 0.33, z), [("mesh", f"TYRE_{name[-2:]}", tyre_pos, tyre[1], 2), blur]))
        body_pos, body_tri = grid(-0.9, 0.9, -2.0, 2.1, 0.6, detail)
        roof = [(x, 1.25, z) for x, _, z in grid(-0.6, 0.6, -0.8, 0.6, 1.25, 3)[0]]
        roof_tri = grid(0, 1, 0, 1, 0, 3)[1]
        return [("mesh", "body", body_pos, body_tri, 0), ("mesh", "glass", roof, roof_tri, 1), *wheels]

    materials = [("EXT_Carpaint", "ksPerPixelMultiMap", "paint.dds", 0), ("GLASS", "ksPerPixelAlpha", "", 1), ("Tyre", "ksTyres", "", 0)]
    textures = {"paint.dds": dds_dxt1(0xF800)}  # pure red
    if plain:
        kn5.write(folder / f"{car}.kn5", nodes(12), materials=materials, textures=textures)
        kn5.write(folder / f"{car}_lod_d.kn5", nodes(6), materials=materials, textures=textures)
        (folder / "lods.ini").write_text(f"[LOD_0]\nFILE={car}.kn5\nIN=0\nOUT=15\n[LOD_3]\nFILE={car}_lod_d.kn5\nIN=15\nOUT=1000\n", encoding="utf-8")
    else:
        (folder / f"{car}.kn5").write_bytes(b"\x00protected by its author" * 10)
    (folder / "data.acd").write_bytes(b"packed")
    (folder / "ui" / "ui_car.json").write_text(json.dumps({
        "name": "Testa Roadster 2015" if plain else "Other Coupe", "brand": "Testa" if plain else "Other", "class": "street",
        "tags": ["#rwd", "manual"], "year": 2015,
        "specs": {"bhp": "300bhp", "torque": "400Nm", "weight": "1100kg", "topspeed": "250km/h", "acceleration": "4.5s 0-100", "pwratio": "3.67kg/hp"},
    }), encoding="utf-8")


def make_install(root: Path) -> Path:
    install = root / "assettocorsa"
    make_track(install, "test_ring", ["full", "short"])
    make_track(install, "mod_oval", [""])
    make_car(install, "testa_roadster")
    make_car(install, "other_coupe", plain=False)
    return install
