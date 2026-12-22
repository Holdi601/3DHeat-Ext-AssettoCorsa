"""Track textures: made-up images in made-up models, no game data."""

from __future__ import annotations

import io
import json
import struct

import numpy as np
from PIL import Image

from heat3d_ext_ac import kn5, textures, track
from tests.fixtures import grid


def png(rgba: np.ndarray) -> bytes:
    out = io.BytesIO()
    Image.fromarray(rgba.astype(np.uint8), "RGBA").save(out, format="PNG")
    return out.getvalue()


def dds_rgba(rgba: np.ndarray) -> bytes:
    """An uncompressed 32-bit DDS (BGRA in memory), as some tracks embed."""
    h, w = rgba.shape[:2]
    head = bytearray(128)
    head[:4] = b"DDS "
    struct.pack_into("<IIIII", head, 4, 124, 0x100F, h, w, w * 4)
    struct.pack_into("<II", head, 76, 32, 0x41)  # pixel format size, RGB | alpha pixels
    struct.pack_into("<IIIII", head, 88, 32, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000)
    bgra = rgba[:, :, [2, 1, 0, 3]].astype(np.uint8)
    return bytes(head) + bgra.tobytes()


def solid(rgb, alpha=255, size=8):
    a = np.zeros((size, size, 4), np.uint8)
    a[:, :, :3] = rgb
    a[:, :, 3] = alpha
    return a


def read_glb(path):
    b = path.read_bytes()
    n = struct.unpack_from("<I", b, 12)[0]
    return json.loads(b[20 : 20 + n])


def make(tmp_path, materials, meshes, textures_):
    root = tmp_path / "assettocorsa" / "content" / "tracks" / "tex_ring"
    (root / "ai").mkdir(parents=True)
    (root / "data").mkdir()
    (root / "data" / "surfaces.ini").write_text("[SURFACE_0]\nKEY=ROAD\nIS_VALID_TRACK=1\n", encoding="utf-8")
    kn5.write(root / "tex_ring.kn5", meshes, materials=materials, textures=textures_)
    return track.layouts_of(root)[0]


def test_dds_and_png_decode_and_shrink():
    big = np.zeros((1024, 2048, 4), np.uint8)
    big[..., 0] = 200
    big[..., 3] = 255
    img = textures.decode(dds_rgba(big))
    assert img.shape == (256, 512, 4) and abs(int(img[..., 0].mean()) - 200) <= 1
    assert textures.decode(png(solid((1, 2, 3))))[0, 0, :3].tolist() == [1, 2, 3]
    assert textures.decode(b"DDS not really") is None


def test_a_course_is_drawn_with_its_textures_cutouts_and_physics_hidden(tmp_path):
    fence = solid((90, 90, 90))
    fence[::2, :, 3] = 0  # holes every other row
    road_uv = [(x / 10, z / 10) for x, _, z in grid(-10, 10, -10, 10)[0]]
    materials = [
        ("road", "ksPerPixel", "road.dds", 0),
        ("fence", "ksPerPixelAT", "fence.png", 0, True),
        ("physics", "ksPerPixel", "", 0),
        ("glass", "ksPerPixelAlpha", "glass.png", 1),
        ("tyremarks", "ksPerPixelAlpha", "marks.png", 1),
        ("grass", "ksGrass", "blades.png", 0, True),
    ]
    tex = {"road.dds": dds_rgba(solid((60, 60, 70))), "fence.png": png(fence), "glass.png": png(solid((150, 200, 220), 100)),
           "marks.png": png(solid((20, 20, 20), 30)), "blades.png": png(solid((40, 120, 30), 200))}
    meshes = [
        ("mesh", "road_visual", *grid(-10, 10, -10, 10), 0, {"uvs": road_uv}),
        ("mesh", "fence_01", *grid(-10, 10, 11, 11.1), 1),
        ("mesh", "1ROAD_physics", *grid(-10, 10, -10, 10), 2, {"renderable": False}),
        ("mesh", "window", *grid(0, 1, 0, 1, 3.0), 3),
        ("mesh", "marks", *grid(0, 1, 0, 1, 0.01), 4),
        ("mesh", "blades", *grid(0, 1, 0, 1, 0.1), 5),
    ]
    lay = make(tmp_path, materials, meshes, tex)
    glb_path, info_path = track.write(lay, tmp_path / "out", log=lambda *_: None)
    doc = read_glb(glb_path)
    by_name = {m["name"]: m for m in doc["materials"]}
    assert by_name["road"]["pbrMetallicRoughness"]["baseColorTexture"]
    assert by_name["fence"]["alphaMode"] == "MASK" and by_name["glass"]["alphaMode"] == "BLEND"
    # A see-through decal nothing of which passes the cut, and the 3D grass, are left out.
    assert "tyremarks" not in by_name and "grass" not in by_name
    mimes = sorted(i["mimeType"] for i in doc["images"])
    assert mimes == ["image/jpeg", "image/png", "image/png"]
    nodes = {n["name"] for n in doc["nodes"]}
    assert "nav:road" in nodes and "ground:road" not in nodes
    nav = next(m for m in doc["meshes"] if m["name"] == "nav:road")
    assert "COLOR_0" in nav["primitives"][0]["attributes"]
    info = json.loads(info_path.read_text(encoding="utf-8"))
    assert info["version"] == track.FORMAT_VERSION and info["textures"] == 3
    # Flat colours when asked for: no image at all.
    glb2, _ = track.write(lay, tmp_path / "flat", textures=False, log=lambda *_: None)
    assert "images" not in read_glb(glb2)


def test_a_skin_file_wins_over_the_embedded_texture(tmp_path):
    lay = make(tmp_path, [("board", "ksPerPixel", "board.dds", 0)], [("mesh", "board", *grid(0, 1, 0, 1), 0)],
               {"board.dds": dds_rgba(solid((255, 0, 0)))})
    skins = lay.root / "skins" / "default"
    skins.mkdir(parents=True)
    (skins / "BOARD.dds").write_bytes(dds_rgba(solid((0, 0, 255))))
    course = track.build(lay, log=lambda *_: None)
    data, mime = course.images[0]
    assert mime == "image/jpeg"
    px = np.asarray(Image.open(io.BytesIO(data)).convert("RGB"))
    assert px[..., 2].mean() > 200 and px[..., 0].mean() < 40


def test_layered_ground_and_detail_maps_are_baked():
    class M:
        def __init__(self, shader, values, slots):
            self.shader, self.values, self.textures, self.name, self.blend, self.alpha_tested = shader, values, slots, "m", 0, False

    white = solid((255, 255, 255), size=16)
    mask = solid((255, 0, 0), alpha=0, size=16)
    mask[:, 8:, 0], mask[:, 8:, 1] = 0, 255  # left half layer R, right half layer G
    details = {"txMask": mask, "txDetailR": solid((0, 200, 0), size=16), "txDetailG": solid((100, 100, 100), size=16)}
    m = M("ksMultilayer", {"multR": 4.0, "multG": 2.0}, {k: k for k in details})
    out = textures.bake(m, white, details.get)
    assert out[0, 0, :3].tolist() == [0, 200, 0] and out[0, -1, :3].tolist() == [100, 100, 100]
    # Black ground under 3D grass takes the grass colour.
    black = solid((0, 0, 0), size=16)
    assert textures.bake(m, black, details.get, grass=(40, 120, 30))[0, 0, 1] > 90
    # A detail map shows where the diffuse alpha is low.
    diffuse = solid((10, 10, 10), alpha=0, size=16)
    diffuse[:, :8, 3] = 255
    m2 = M("ksPerPixelMultiMap", {"detailUVMultiplier": 4.0}, {"txDetail": "d"})
    out2 = textures.bake(m2, diffuse, lambda slot: solid((200, 180, 160), size=16))
    assert out2[0, 0, :3].tolist() == [10, 10, 10] and out2[0, -1, :3].tolist() == [200, 180, 160]
    m3 = M("ksPerPixelMultiMap", {"detailUVMultiplier": 0.0}, {"txDetail": "d"})
    assert textures.bake(m3, diffuse, lambda slot: solid((200, 180, 160), size=16)) is diffuse


def test_a_detail_stretched_far_past_the_image_is_cropped_not_scaled_up():
    # A multiplier of 0.0015 (a real track's ground layer): a 512 px image shows 0.15 % of the detail, which used to
    # be scaled up to 341,333 px a side first (MemoryError). Now only the corner that shows is stretched to the image.
    detail = np.zeros((512, 512, 4), np.uint8)
    detail[:, :, 0] = 200  # red everywhere ...
    detail[:2, :2, :3] = (10, 20, 30)  # ... but the corner that shows
    out = textures.tiled(detail, 0.0015, 512, 256)
    assert out.shape == (256, 512, 3)
    assert np.allclose(out[0, 0], (10, 20, 30)) and np.allclose(out[-1, -1], (10, 20, 30))
    # Repeats of at least one across still tile as before.
    two = textures.tiled(detail, 2.0, 512, 512)
    assert two.shape == (512, 512, 3) and np.allclose(two[0, 0], two[256, 256])


def dds_argb4444(rgba: np.ndarray) -> bytes:
    """A 16-bit A4R4G4B4 DDS, as a layered ground's mask often is."""
    h, w = rgba.shape[:2]
    head = bytearray(128)
    head[:4] = b"DDS "
    struct.pack_into("<IIIII", head, 4, 124, 0x100F, h, w, w * 2)
    struct.pack_into("<II", head, 76, 32, 0x41)
    struct.pack_into("<IIIII", head, 88, 16, 0x0F00, 0x00F0, 0x000F, 0xF000)
    q = (rgba.astype(np.uint32) // 17).astype(np.uint16)
    px = (q[:, :, 3] << 12) | (q[:, :, 0] << 8) | (q[:, :, 1] << 4) | q[:, :, 2]
    return bytes(head) + px.astype("<u2").tobytes()


def test_a_sixteen_bit_mask_with_no_alpha_keeps_its_weights_when_shrunk():
    # A layered ground's mask: red where layer R shows, green where G does, its alpha (layer A) 0 everywhere.
    mask = np.zeros((16, 16, 4), np.uint8)
    mask[:, :8, 0] = 255
    mask[:, 8:, 1] = 255
    got = textures.decode(dds_argb4444(mask), largest=8)
    assert got.shape == (8, 8, 4)
    assert (got[:, :3, 0] >= 250).all() and (got[:, 5:, 1] >= 250).all() and (got[:, :, 3] == 0).all()
    assert textures.decode(dds_argb4444(mask))[0, 0].tolist() == [255, 0, 0, 0]
