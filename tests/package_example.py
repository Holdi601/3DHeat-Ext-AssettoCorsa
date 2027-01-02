"""The made-up example the packed program runs on a clean machine (tools/check_package.py): a textured track and a track layout
become courses, a replay a session, a car with a skin a car file."""

from __future__ import annotations

from pathlib import Path

from tests import test_carskins, test_textures as tex
from tests.fixtures import grid, make_install
from tests.test_ac import _replay


def make(folder: Path) -> dict:
    install = make_install(folder)
    fence = tex.solid((90, 90, 90))
    fence[::2, :, 3] = 0
    tex.make(folder, [("road", "ksPerPixel", "road.dds", 0), ("fence", "ksPerPixelAT", "fence.png", 0, True)],
             [("mesh", "1ROAD_main", *grid(-10, 10, -10, 10), 0), ("mesh", "fence_01", *grid(-10, 10, 11, 11.1), 1)],
             {"road.dds": tex.dds_rgba(tex.solid((60, 60, 70))), "fence.png": tex.png(fence)})
    test_carskins.make_car(install, "testa_coupe", skins={"00_red": (200, 0, 0)})
    _replay(folder)
    return {"games": {"ac": install.name},
            "run": [["extract", "tex_ring", "test_ring@short"],
                    ["info", "AC_test_R", "--json"],
                    ["convert", "AC_test_R", "-o", "out"],
                    ["heat3d-ac", "cars", "--install", install.name, "-o", "out/ac.h3dcars"]],
            "expect": ["levels/assetto-corsa/courses/tex_ring.glb", "levels/assetto-corsa/courses/test_ring__short.glb",
                       "out/*.session.json", "out/ac.h3dcars"]}
