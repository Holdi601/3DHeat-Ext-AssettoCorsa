"""Car skins in the car file (version 3): made-up models, skins and images, no game data."""

from __future__ import annotations

import io
import json
import struct

import numpy as np
import pytest
from PIL import Image

from heat3d_ext_ac import carskins, cars, kn5
from tests.fixtures import translate


def png(rgba: np.ndarray) -> bytes:
    out = io.BytesIO()
    Image.fromarray(rgba.astype(np.uint8), "RGBA").save(out, format="PNG")
    return out.getvalue()


def solid(rgb, alpha=255, size=16):
    a = np.zeros((size, size, 4), np.uint8)
    a[:, :, :3] = rgb
    a[:, :, 3] = alpha
    return a


def quad(x0, x1, y, z0, z1, uv=((0, 0), (1, 0), (0, 1), (1, 1))):
    return [(x0, y, z0), (x1, y, z0), (x0, y, z1), (x1, y, z1)], [(0, 1, 2), (1, 3, 2)], {"uvs": list(uv)}


def make_car(root, car, *, skins=None):
    """A car: a body whose paint is the skin's detail texture under a clear diffuse, a carbon part sharing
    that diffuse, glass, a cut-out logo, a sun strip decal and four tyres with a normal map."""
    folder = root / "content" / "cars" / car
    (folder / "ui").mkdir(parents=True)
    wheels = []
    for name, (x, z) in (("WHEEL_LF", (0.8, 1.3)), ("WHEEL_RF", (-0.8, 1.3)), ("WHEEL_LR", (0.8, -1.2)), ("WHEEL_RR", (-0.8, -1.2))):
        pos, tri, opt = quad(-0.1, 0.1, 0.0, -0.33, 0.33)
        disc = [(p[0], p[2], 0.0) for p in pos]
        wheels.append(("dummy", name, translate(x, 0.33, z), [("mesh", f"TYRE_{name[-2:]}", disc, tri, 4, opt)]))
    # The body uses the left half of the diffuse, the carbon part the right half.
    body = quad(-0.9, 0.9, 0.6, -2.0, 2.1, ((0, 0), (0.5, 0), (0, 1), (0.5, 1)))
    carbon = quad(-0.9, 0.9, 0.7, -2.0, -1.5, ((0.5, 0), (1, 0), (0.5, 1), (1, 1)))
    nodes = [("mesh", "body", body[0], body[1], 0, body[2]), ("mesh", "carbon", carbon[0], carbon[1], 1, carbon[2]),
             ("mesh", "glass", *quad(-0.6, 0.6, 1.25, -0.8, 0.6)[:2], 2, quad(-0.6, 0.6, 1.25, -0.8, 0.6)[2]),
             ("mesh", "logo", *quad(-0.2, 0.2, 0.65, 1.8, 2.0)[:2], 3, quad(-0.2, 0.2, 0.65, 1.8, 2.0)[2]),
             ("mesh", "banner", *quad(-0.5, 0.5, 1.26, 0.5, 0.6)[:2], 5, quad(-0.5, 0.5, 1.26, 0.5, 0.6)[2]), *wheels]
    clear = solid((20, 20, 20), alpha=0)  # the paint shows through everywhere
    logo = solid((255, 255, 255), alpha=255)
    logo[:8] = (0, 0, 0, 0)  # half cut away
    # A tyre normal map with one bump drawn green-down, its diffuse showing the bump's height.
    yy, xx = np.mgrid[0:32, 0:32]
    height = np.exp(-((xx - 16.0) ** 2 + (yy - 16.0) ** 2) / 30.0)
    gx, gy = np.gradient(height)  # rows, columns
    n = np.stack([-gy * 4, gx * 4, np.ones_like(height)], axis=-1)  # red against the slope across, green up
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    tyre_nm = np.dstack([np.round(n * 127.5 + 127.5), np.full((32, 32), 255)]).astype(np.uint8)
    tyre_d = np.dstack([np.repeat((height * 255)[:, :, None], 3, axis=2), np.full((32, 32), 255)]).astype(np.uint8)
    multimap = {"txDetail": "metal_detail.dds", "detailUVMultiplier": 1.0, "useDetail": 1.0, "txMaps": "skin_map.png",
                "ksSpecular": 1.0, "ksSpecularEXP": 50.0, "fresnelMaxLevel": 0.6}
    carbon_m = {**multimap, "txDetail": "carbon.dds"}
    materials = [("EXT_Carpaint", "ksPerPixelMultiMap_damage_dirt", "skin.png", 0, False, multimap),
                 ("EXT_Carbon", "ksPerPixelMultiMap", "skin.png", 0, False, carbon_m),
                 ("EXT_Glass", "ksPerPixelNM", "glass.png", 1),
                 ("EXT_Logo", "ksPerPixelMultiMap_AT", "logo.png", 0, True, {"ksAlphaRef": 0.5}),
                 ("EXT_Tyre", "ksTyres", "tyre_d.png", 0, False, {"txNormal": "tyre_nm.png"}),
                 ("INT_Banner", "ksPerPixelReflection", "banner.png", 1)]
    maps = solid((255, 255, 255))
    maps[:, 8:, 1:3] = (20, 0)  # the right half dull, no reflections
    textures = {"skin.png": png(clear), "metal_detail.dds": png(solid((0, 0, 255))), "carbon.dds": png(solid((30, 30, 30))),
                "skin_map.png": png(maps), "glass.png": png(solid((10, 10, 10), alpha=100)), "logo.png": png(logo),
                "tyre_d.png": png(tyre_d), "tyre_nm.png": png(tyre_nm), "banner.png": png(solid((200, 0, 0), alpha=180))}
    kn5.write(folder / f"{car}.kn5", nodes, materials=materials, textures=textures)
    for skin, rgb in (skins or {}).items():
        (folder / "skins" / skin).mkdir(parents=True)
        (folder / "skins" / skin / "metal_detail.dds").write_bytes(png(solid(rgb)))
    (folder / "ui" / "ui_car.json").write_text(json.dumps({"name": f"Testa {car}", "brand": "Testa", "year": 2020}), encoding="utf-8")


def read(path):
    raw = path.read_bytes()
    (n,) = struct.unpack_from("<I", raw, 8)
    return raw, json.loads(raw[12 : 12 + n])


def test_the_first_skin_paints_the_car_and_every_image_is_where_the_header_says(tmp_path):
    install = tmp_path / "assettocorsa"
    # Two cars, the same skin colour: their equal images are written once.
    make_car(install, "testa_a", skins={"b_blue": (0, 0, 200), "a_red": (200, 0, 0)})
    make_car(install, "testa_b", skins={"00_red": (200, 0, 0)})
    out = tmp_path / "ac.h3dcars"
    res = cars.build_pack(install, out, log=lambda *_: None)
    assert res["cars"] == 2
    raw, head = read(out)
    assert raw[:8] == b"H3DCARS3" and head["version"] == 3
    header, blobs = cars.read_pack(out)
    for car, data in zip(head["cars"], blobs):
        mats = {m["name"]: m for m in car["materials"]}
        images = car["images"]
        for im in images:
            assert im["at"] % 4 == 0
            with Image.open(io.BytesIO(raw[im["at"] : im["at"] + im["bytes"]])) as pic:
                pic.load()
                assert pic.size == (im["width"], im["height"])
                assert pic.format == {"image/jpeg": "JPEG", "image/png": "PNG"}[im["mime"]]
        # The paint is the first skin's (a_red) detail colour under the clear diffuse, the carbon its own detail.
        paint, carbon = mats["EXT_Carpaint"], mats["EXT_Carbon"]
        assert paint["kind"] == "paint" and paint["texture"] == carbon["texture"]
        assert paint["colour"][0] > 0.7 and paint["colour"][2] < 0.1
        assert carbon["colour"] == pytest.approx([0.118, 0.118, 0.118], abs=0.03)
        img = images[paint["texture"]]
        with Image.open(io.BytesIO(raw[img["at"] : img["at"] + img["bytes"]])) as pic:
            px = np.asarray(pic.convert("RGB")).astype(int)
        w = px.shape[1]
        assert px[:, : w // 2 - 1, 0].mean() > 170 and px[:, w // 2 + 1 :, 0].mean() < 60
        # Glass blended by its texture, the logo cut out, the sun strip a blended decal.
        assert mats["EXT_Glass"]["kind"] == "glass" and mats["EXT_Glass"]["alphaMode"] == "BLEND" and 0 < mats["EXT_Glass"]["alpha"] < 1
        assert images[mats["EXT_Glass"]["texture"]]["mime"] == "image/png"
        assert mats["EXT_Logo"]["alphaMode"] == "MASK" and mats["EXT_Logo"]["alphaCutoff"] == 0.5 and mats["EXT_Logo"]["doubleSided"]
        assert mats["INT_Banner"]["kind"] == "decal" and mats["INT_Banner"]["alphaMode"] == "BLEND"
        # The tyre's normal map, turned green-up; the paint's gloss map as roughness where it varies.
        assert "normalTexture" in mats["EXT_Tyre"] and "mrTexture" in paint and paint["roughness"] == 1.0
        assert 0 < mats["EXT_Glass"]["roughness"] <= 1 and mats["EXT_Glass"]["metallic"] == 0
        # Texture coordinates per piece, 4-byte aligned, as glTF's v.
        body = next(p for p in car["lods"][0]["parts"] if p["role"] == "body")
        for pc in body["pieces"]:
            assert pc["uvAt"] % 4 == 0
            uv = np.frombuffer(data, "<f4", pc["vertices"] * 2, pc["uvAt"]).reshape(-1, 2)
            assert uv.min() >= 0 and uv.max() <= 1
    a, b = head["cars"]
    ta = a["images"][a["materials"][0]["texture"]]
    tb = b["images"][b["materials"][0]["texture"]]
    assert (ta["at"], ta["bytes"]) == (tb["at"], tb["bytes"])
    # Without textures: version 2 as before.
    cars.build_pack(install, tmp_path / "v2.h3dcars", textures=False, log=lambda *_: None)
    assert (tmp_path / "v2.h3dcars").read_bytes()[:8] == b"H3DCARS2"


def test_the_skin_the_game_shows_first(tmp_path):
    for names, want in ((["b", "A_first", "default"], "default"), (["b_two", "A_one"], "A_one"), ([], None)):
        folder = tmp_path / str(len(names)) / "car"
        for n in names:
            (folder / "skins" / n).mkdir(parents=True)
        got = carskins.skin_folder(folder)
        assert (got.name if got else None) == want


def bump_maps(green_down: bool):
    yy, xx = np.mgrid[0:48, 0:48]
    height = np.exp(-((xx - 20.0) ** 2 / 40.0 + (yy - 26.0) ** 2 / 25.0))
    d_row, d_col = np.gradient(height)
    up = d_row  # the slope towards the image's top is minus the slope down the rows: normal y (up) = +d_row
    n = np.stack([-d_col * 5, (-up if green_down else up) * 5, np.ones_like(height)], axis=-1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    normal = np.dstack([np.round(n * 127.5 + 127.5), np.full(height.shape, 255)]).astype(np.uint8)
    diffuse = np.dstack([np.repeat(np.round(height * 255)[:, :, None], 3, axis=2), np.full(height.shape, 255)]).astype(np.uint8)
    return normal, diffuse


def test_a_normal_maps_convention_is_read_off_the_map():
    gl, diffuse = bump_maps(False)
    dx, _ = bump_maps(True)
    assert carskins.normal_flip(gl, diffuse) is False
    assert carskins.normal_flip(dx, diffuse) is True
    assert carskins.normal_flip(gl, solid((9, 9, 9), size=48)) is None
    # Turned green-up, the two are the same map; blue rebuilt.
    assert np.abs(carskins.gl_normal(dx, True).astype(int) - carskins.gl_normal(gl, False).astype(int)).max() <= 2
    flat = np.full((8, 8, 4), (128, 128, 255, 255), np.uint8)
    assert carskins.is_flat_normal(flat) and not carskins.is_flat_normal(gl)


def test_roughness_from_the_shader_values():
    sharp, broad = carskins.roughness_of(1.0, 600.0, 0.0), carskins.roughness_of(1.0, 10.0, 0.0)
    assert sharp < broad < 1
    assert carskins.roughness_of(0.0, 600.0, 0.0) == pytest.approx(1.0)  # no highlight: matte
    assert carskins.roughness_of(0.0, 0.0, 0.6) == pytest.approx(0.15)  # reflects: glossy
    m = kn5.Material("chrome", "ksPerPixel", values={"ksSpecular": 1.0, "ksSpecularEXP": 100.0, "fresnelMaxLevel": 0.8})
    r, metal, img = carskins.material_maps(m, None, True, 256)
    assert img is None and metal == 1.0 and 0 < r < 0.5
    maps = solid((255, 255, 255), size=32)
    maps[:, 16:] = (0, 0, 0, 255)
    r, metal, img = carskins.material_maps(m, maps, True, 256)
    assert (r, metal) == (1.0, 1.0) and img.shape == (32, 32, 3)
    assert img[0, 0, 2] == 255 and img[0, 20, 2] == 0 and img[0, 0, 1] < img[0, 20, 1]


def test_the_budget_drops_maps_then_halves_images():
    rng = np.random.default_rng(3)
    noisy = lambda: rng.integers(0, 255, (512, 512, 4), dtype=np.uint8)
    wants = {("base", "a", False): carskins.Want(("base", "a", False), noisy(), False, 512, 0.8, "base"),
             ("normal", "n", False): carskins.Want(("normal", "n", False), noisy()[:, :, :3], False, 512, 0.1, "normal")}
    uses = [{"texture": ("base", "a", False), "normalTexture": ("normal", "n", False)}]
    carskins._fit(wants, uses, 120_000)
    assert list(wants) == [("base", "a", False)] and "normalTexture" not in uses[0]
    assert wants[("base", "a", False)].largest < 512 and len(wants[("base", "a", False)].encode()[0]) <= 120_000
