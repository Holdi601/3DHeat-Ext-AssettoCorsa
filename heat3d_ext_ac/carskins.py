"""
How a car looks in the game: its default skin's textures on each material, for
the car file (version 3).

A car's model embeds its textures; the car's skins (`skins/<name>/`) hold the
livery's own copies of some of them by the same file name, and the game draws
those. The skin used is the one the game picks first: `skins/default` when there
is one, else the first folder by name.

Per material (its shader's slots and values, see `kn5.Material`):

- the base colour is `txDiffuse`, with the detail texture shown where the
  diffuse texture's alpha is low as the `ksPerPixelMultiMap` shaders do (a
  car's paint colour is often its skin's detail texture, `metal_detail.dds`,
  under a clear diffuse). Where several materials share one diffuse texture
  with different details (paint, carbon, plastic), each texel takes the detail
  of the material whose faces cover it;
- `txNormal`, a tangent-space normal map, is written in glTF's convention
  (green up). Car models mix maps made green-up and green-down; each map's
  convention is read off the map itself, by whether its slopes agree with the
  edges of the diffuse texture drawn over the same places (green-up when that
  says nothing). Flat, damage and motion-blur maps are left out;
- `txMaps` (red: specular, green: gloss, blue: reflection) and the shader's
  `ksSpecular`, `ksSpecularEXP` and `fresnelMaxLevel` give a roughness, and for
  mirror-like chrome a metal mask, written as a glTF metallic-roughness image
  (green roughness, blue metallic) where it varies over the surface, else as
  the material's constant `roughness` and `metallic`;
- glass is blended by its texture's alpha, alpha-tested materials (grilles,
  logos) cut out, other blended ones (sun strips, rim decals) blended as decals.

Images are JPEG (PNG where alpha is used), base colour at most 1,024 pixels
across (256 for tyres, glass, lamps and small parts), normal and roughness maps
at most 512, about 4 MB a car at most: past that the smallest surfaces lose
their normal and roughness maps first, then the largest images are halved.
"""

from __future__ import annotations

import hashlib
import io
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .textures import bake, decode

BASE_LARGEST = 1024
MAPS_LARGEST = 512
SMALL = 256
#: Bytes of images a car may carry.
BUDGET = 4_000_000
JPEG_QUALITY = 85
MAPS_QUALITY = 90
#: A material on less of the car than this (share of its finest level's faces) is a small part.
SMALL_SHARE = 0.02

GLASS_WORDS = ("glass", "window", "windscreen", "windshield", "vetro", "lexan", "perspex", "visor")
DECAL_WORDS = ("decal", "logo", "sticker", "number", "banner", "livery", "sponsor", "plate", "text")
#: Normal maps that are not the surface's own relief.
SKIP_NORMAL_WORDS = ("flat", "damage", "blur", "null")
#: Shaders the game draws only when the car is damaged.
DAMAGE_SHADERS = ("ksBrokenGlass",)


def skin_folder(car_folder: Path) -> Path | None:
    """The skin the game shows first: `skins/default`, else the first skin folder by name."""
    root = Path(car_folder) / "skins"
    if not root.is_dir():
        return None
    folders = [p for p in root.iterdir() if p.is_dir()]
    for p in folders:
        if p.name.lower() == "default":
            return p
    folders.sort(key=lambda p: p.name.lower())
    return folders[0] if folders else None


@dataclass
class Source:
    """Where a car's textures come from: its skin folder first, then the model file that names them."""

    skin: Path | None = None
    failed: list[str] = field(default_factory=list)
    _skin_files: dict[str, Path] | None = None
    _decoded: dict[str, np.ndarray | None] = field(default_factory=dict)

    def raw(self, name: str, model) -> bytes | None:
        if self.skin is not None:
            if self._skin_files is None:
                self._skin_files = {p.name.lower(): p for p in self.skin.iterdir() if p.is_file()}
            p = self._skin_files.get(name.lower())
            if p is not None:
                return p.read_bytes()
        span = model.texture_spans.get(name) if model is not None else None
        if span is None or model.data is None:
            return None
        at, size = span
        return bytes(model.data[at : at + size])

    def pixels(self, name: str, model) -> np.ndarray | None:
        """RGBA uint8, at most `BASE_LARGEST` across; None when missing or unreadable (counted)."""
        key = name.lower()
        if key not in self._decoded:
            raw = self.raw(name, model)
            image = decode(raw, BASE_LARGEST) if raw else None
            if raw and image is None:
                self.failed.append(name)
            self._decoded[key] = image
        return self._decoded[key]


def resized(image: np.ndarray, largest: int) -> np.ndarray:
    from PIL import Image

    h, w = image.shape[:2]
    scale = largest / max(w, h)
    if scale >= 1:
        return image
    mode = {1: "L", 3: "RGB", 4: "RGBA"}[image.shape[2] if image.ndim == 3 else 1]
    im = Image.fromarray(np.ascontiguousarray(image), mode)
    return np.asarray(im.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS))


def encode(image: np.ndarray, *, alpha: bool, quality: int = JPEG_QUALITY) -> tuple[bytes, str]:
    from PIL import Image

    out = io.BytesIO()
    if alpha:
        Image.fromarray(np.ascontiguousarray(image), "RGBA").save(out, format="PNG", optimize=True)
        return out.getvalue(), "image/png"
    Image.fromarray(np.ascontiguousarray(image[:, :, :3]), "RGB").save(out, format="JPEG", quality=quality)
    return out.getvalue(), "image/jpeg"


# ------------------------------------------------------------------ maps


def normal_flip(normal: np.ndarray, diffuse: np.ndarray | None) -> bool | None:
    """
    Whether a normal map stores green down (DirectX style): its slopes must agree with the edges of the
    diffuse texture over the same texels - red with the edges across, green with the edges down. If green
    disagrees where red agrees the map is green-down. None when the diffuse says too little to tell.
    """
    if diffuse is None:
        return None
    from PIL import Image

    h, w = normal.shape[:2]
    d = diffuse
    if d.shape[:2] != (h, w):
        d = np.asarray(Image.fromarray(np.ascontiguousarray(d), "RGBA").resize((w, h), Image.BILINEAR))
    n = normal.astype(np.float64) / 255.0
    best = None
    for height in (d[:, :, :3].astype(np.float64).mean(axis=2) / 255.0, d[:, :, 3].astype(np.float64) / 255.0):
        if height.std() < 0.02:
            continue
        across = np.zeros_like(height)
        down = np.zeros_like(height)
        across[:, 1:-1] = (height[:, 2:] - height[:, :-2]) / 2
        down[1:-1] = (height[2:] - height[:-2]) / 2
        a = _corr(n[:, :, 0], -across)
        b = _corr(n[:, :, 1], down)
        strength = min(abs(a), abs(b))
        if strength > 0.2 and (best is None or strength > best[0]):
            best = (strength, a * b < 0)
    return None if best is None else best[1]


def _corr(a: np.ndarray, b: np.ndarray) -> float:
    a = a - a.mean()
    b = b - b.mean()
    den = math.sqrt(float((a * a).sum()) * float((b * b).sum()))
    return float((a * b).sum()) / den if den > 1e-12 else 0.0


def is_flat_normal(normal: np.ndarray) -> bool:
    rg = normal[:, :, :2].astype(np.float64)
    return bool(rg.std(axis=(0, 1)).max() < 3.0)


def gl_normal(normal: np.ndarray, flip: bool) -> np.ndarray:
    """RGB uint8 in glTF's convention (green up), blue rebuilt from red and green."""
    x = normal[:, :, 0].astype(np.float64) / 127.5 - 1.0
    y = normal[:, :, 1].astype(np.float64) / 127.5 - 1.0
    if flip:
        y = -y
    z = np.sqrt(np.clip(1.0 - x * x - y * y, 0.0, 1.0))
    out = np.stack([x, y, z], axis=-1) * 127.5 + 127.5
    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def roughness_of(spec: np.ndarray | float, exponent: np.ndarray | float, reflect: np.ndarray | float):
    """
    A roughness (glTF, perceptual 0-1) from a Blinn-Phong highlight: exponent n -> (2 / (n + 2)) ** 0.25,
    raised toward 1 as the highlight weakens (specular below 0.5), lowered toward 0.15 where the game
    reflects its surroundings (reflection level up to 0.5).
    """
    n = np.maximum(np.asarray(exponent, dtype=np.float64), 0.0)
    r = (2.0 / (n + 2.0)) ** 0.25
    r = 1.0 - (1.0 - r) * np.clip(np.asarray(spec, dtype=np.float64) / 0.5, 0.0, 1.0)
    shine = 1.0 - 0.85 * np.clip(np.asarray(reflect, dtype=np.float64) / 0.5, 0.0, 1.0)
    return np.minimum(r, shine)


def material_maps(material, maps: np.ndarray | None, metal: bool, largest: int):
    """
    (roughness, metallic) constants and, where they vary over the surface, a glTF metallic-roughness image
    (RGB uint8: R 255, G roughness, B metallic) - or None.
    """
    v = material.values
    spec = float(v.get("ksSpecular", 0.0) or 0.0)
    exp = float(v.get("ksSpecularEXP", 0.0) or 0.0)
    refl = float(v.get("fresnelMaxLevel", 0.0) or 0.0)
    if maps is None:
        r = float(roughness_of(spec, exp, refl))
        return round(r, 3), (1.0 if metal and refl >= 0.5 else 0.0), None
    m = resized(maps, largest).astype(np.float64) / 255.0
    h, w = m.shape[:2]
    reflect = refl * m[:, :, 2]
    rough = roughness_of(spec * m[:, :, 0], exp * np.maximum(m[:, :, 1], 0.02), reflect)
    metallic = (m[:, :, 2] if (metal and refl >= 0.5) else np.zeros((h, w)))
    r_mean, m_mean = float(rough.mean()), float(metallic.mean())
    if rough.std() < 0.03 and metallic.std() < 0.03:
        return round(r_mean, 3), round(m_mean, 3), None
    img = np.stack([np.full((h, w), 255.0), rough * 255.0, metallic * 255.0], axis=-1)
    return 1.0, (1.0 if metallic.max() > 0 else 0.0), np.clip(np.round(img), 0, 255).astype(np.uint8)


# ------------------------------------------------------------------ dressing


@dataclass
class Want:
    """One image a car asks for, before the budget settles its size."""

    key: tuple
    pixels: np.ndarray
    alpha: bool
    largest: int
    share: float
    kind: str  # base | normal | mr
    quality: int = JPEG_QUALITY
    encoded: tuple[bytes, str, int, int] | None = None

    def encode(self) -> tuple[bytes, str, int, int]:
        if self.encoded is None:
            px = resized(self.pixels, self.largest)
            raw, mime = encode(px, alpha=self.alpha, quality=self.quality)
            self.encoded = (raw, mime, int(px.shape[1]), int(px.shape[0]))
        return self.encoded


def alpha_of(material, kind: str) -> tuple[str, float]:
    """The glTF alpha mode and cut-off the game's blend settings and shader give a material."""
    if material.alpha_tested or material.shader.endswith("_AT"):
        ref = float(material.values.get("ksAlphaRef", 0.0) or 0.0)
        return "MASK", (ref if 0.05 <= ref <= 0.95 else 0.5)
    if material.blend == 1 or (kind == "glass" and material.shader == "ksWindscreen"):
        return "BLEND", 0.5
    return "OPAQUE", 0.5


def dress(entries: list[dict], sources: list, shares: list[float], source: Source, *, budget: int = BUDGET,
          uv_faces: dict[int, np.ndarray] | None = None) -> list[dict]:
    """
    `uv_faces` gives per material index its faces' texture coordinates ((n, 3, 2), the finest level), which
    say whose detail texture a shared diffuse texture's texel takes.

    Gives each material entry its images and surface values in place (`texture`, `normalTexture`,
    `mrTexture`, `alphaMode`, ...); returns the car's images as the file lists them, without offsets:
    [{"data", "mime", "width", "height"}].
    """
    wants: dict[tuple, Want] = {}
    uses: list[dict[str, tuple]] = []
    users: dict[tuple, list] = {}
    for i, (entry, (material, model)) in enumerate(zip(entries, sources)):
        use: dict[str, tuple] = {}
        uses.append(use)
        share = shares[i] if i < len(shares) else 0.0
        kind = entry["kind"]
        mode, cutoff = alpha_of(material, kind)
        words = f"{material.name} {material.textures.get('txDiffuse', '')}".lower()
        if mode != "OPAQUE" and kind != "glass" and any(w in words for w in DECAL_WORDS):
            kind = entry["kind"] = "decal"
        entry["alphaMode"] = mode
        if mode == "MASK":
            entry["alphaCutoff"] = round(cutoff, 3)
            entry["doubleSided"] = True
        name = material.textures.get("txDiffuse")
        diffuse = source.pixels(name, model) if name else None
        small = kind in ("glass", "tyre", "light", "taillight") or share < SMALL_SHARE
        if diffuse is not None:
            a = diffuse[:, :, 3]
            alpha = mode != "OPAQUE" and bool((a < 250).any())
            if mode == "MASK" and not alpha:
                entry["alphaMode"] = mode = "OPAQUE"
                entry.pop("alphaCutoff", None)
                entry.pop("doubleSided", None)
            if mode == "MASK" and float((a >= cutoff * 255).mean()) < 0.005:
                alpha = True  # nearly all cut away: still the game's look
            rgb = diffuse[:, :, :3].reshape(-1, 3)
            solid = a.reshape(-1) >= 128
            mean = (rgb[solid] if solid.any() else rgb).mean(axis=0) / 255.0
            entry["colour"] = [round(float(c), 3) for c in mean]
            if mode == "BLEND":
                entry["alpha"] = round(float(np.clip(a.mean() / 255.0, 0.15, 0.9)), 3)
            else:
                entry.pop("alpha", None)
            largest = SMALL if small else (BASE_LARGEST if (kind == "paint" or share >= 0.15) else MAPS_LARGEST)
            key = ("base", name.lower(), alpha)
            w = wants.get(key)
            if w is None:
                w = wants[key] = Want(key, diffuse, alpha, largest, share, "base")
            else:
                w.largest, w.share = max(w.largest, largest), w.share + share
            users.setdefault(key, []).append((i, material, model, share))
            use["texture"] = key
        elif mode == "BLEND" and "alpha" not in entry:
            entry["alpha"] = 0.45
        metal = kind == "chrome"
        maps_name = material.textures.get("txMaps")
        maps = source.pixels(maps_name, model) if maps_name else None
        mr_largest = SMALL if small else MAPS_LARGEST
        r, m, img = material_maps(material, maps, metal, mr_largest)
        entry["roughness"], entry["metallic"] = r, m
        if img is not None and share >= SMALL_SHARE:
            key = ("mr", material.name)
            wants[key] = Want(key, img, False, mr_largest, share, "mr", MAPS_QUALITY)
            use["mrTexture"] = key
        elif img is not None:
            entry["roughness"] = round(float(img[:, :, 1].mean() / 255.0), 3)
            entry["metallic"] = round(float(img[:, :, 2].mean() / 255.0), 3)
        nname = material.textures.get("txNormal")
        if (nname and not any(w in nname.lower() for w in SKIP_NORMAL_WORDS)
                and not float(material.values.get("nmObjectSpace", 0.0) or 0.0)
                and (share >= SMALL_SHARE or kind in ("tyre", "rim"))):
            normal = source.pixels(nname, model)
            if normal is not None and not is_flat_normal(normal):
                flip = normal_flip(normal, diffuse)
                key = ("normal", nname.lower(), bool(flip))
                w = wants.get(key)
                if w is None:
                    nl = SMALL if kind in ("tyre", "glass") else MAPS_LARGEST
                    wants[key] = Want(key, gl_normal(resized(normal, MAPS_LARGEST), bool(flip)), False, nl, share, "normal", MAPS_QUALITY)
                else:
                    w.share += share
                use["normalTexture"] = key
    for key, who in users.items():
        w = wants[key]
        w.pixels = baked(w.pixels, who, source, uv_faces or {}, alpha=w.alpha)
        if not w.alpha:
            rgb = w.pixels[:, :, :3].reshape(-1, 3).astype(np.float64)
            for i, *_ in who:
                # The colour as drawn: this material's own texels when its faces say where they are.
                own = _texels(w.pixels.shape[:2], (uv_faces or {}).get(i))
                pick = rgb[own.reshape(-1)] if own is not None and own.any() else rgb
                entries[i]["colour"] = [round(float(c) / 255.0, 3) for c in pick.mean(axis=0)]
    _fit(wants, uses, budget)
    # The images kept, in a stable order, once each by their bytes.
    images: list[dict] = []
    by_hash: dict[str, int] = {}
    index: dict[tuple, int] = {}
    for key, w in wants.items():
        raw, mime, width, height = w.encode()
        digest = hashlib.sha1(raw).hexdigest()
        if digest not in by_hash:
            by_hash[digest] = len(images)
            images.append({"data": raw, "mime": mime, "width": width, "height": height})
        index[key] = by_hash[digest]
    for entry, use in zip(entries, uses):
        for field_name, key in use.items():
            if key in index:
                entry[field_name] = index[key]
    return images


def _fit(wants: dict[tuple, Want], uses: list[dict[str, tuple]], budget: int) -> None:
    """Drop and shrink images until the car's images fit the budget (see the module's notes)."""

    def total() -> int:
        return sum(len(w.encode()[0]) for w in wants.values())

    def drop(key: tuple) -> None:
        wants.pop(key, None)
        for use in uses:
            for f, k in list(use.items()):
                if k == key:
                    del use[f]

    while wants and total() > budget:
        extras = sorted((w for w in wants.values() if w.kind != "base"), key=lambda w: w.share)
        if extras:
            drop(extras[0].key)
            continue
        # Halve the image with the most bytes for the surface it covers.
        w = max(wants.values(), key=lambda w: len(w.encode()[0]) / max(w.share, 1e-3))
        if w.largest <= 64:
            drop(w.key)
            continue
        w.largest //= 2
        w.encoded = None


def _detail_key(material) -> tuple:
    """What a material's detail adds to its diffuse texture (equal keys bake equally)."""
    if not material.shader.startswith("ksPerPixelMultiMap") or material.shader.endswith("_AT"):
        return ()
    detail = material.textures.get("txDetail", "")
    times = float(material.values.get("detailUVMultiplier", 0.0) or 0.0)
    if not detail or detail.lower().startswith("null") or times <= 0 or float(material.values.get("useDetail", 1.0) or 0.0) == 0.0:
        return ()
    return (detail.lower(), times)


def _texels(shape: tuple[int, int], faces: np.ndarray | None) -> np.ndarray | None:
    """Which texels of an image (h, w) a set of UV triangles covers (bool), or None without any."""
    if faces is None or not len(faces):
        return None
    from PIL import Image, ImageDraw

    h, w = shape
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    tri = np.asarray(faces, dtype=np.float64)
    # A face on a repeat of the image is moved onto the image itself.
    tri = tri - np.floor(tri.mean(axis=1, keepdims=True))
    px = tri * np.array([w, h])
    for t in px:
        draw.polygon([(float(t[0, 0]), float(t[0, 1])), (float(t[1, 0]), float(t[1, 1])), (float(t[2, 0]), float(t[2, 1]))], fill=255)
    return np.asarray(mask) > 0


def baked(diffuse: np.ndarray, who: list, source: Source, uv_faces: dict[int, np.ndarray], *, alpha: bool) -> np.ndarray:
    """
    A diffuse texture with its materials' detail textures baked in (`textures.bake`, the multimap
    shaders' lerp(detail, diffuse, alpha)). Several materials with different details: each texel takes the
    detail of the material whose faces cover it, else of the material on the most of the car.
    """
    if alpha:
        return diffuse  # alpha-tested or blended: its alpha is the cut, not a detail mask
    kinds: dict[tuple, list] = {}
    for i, material, model, share in who:
        kinds.setdefault(_detail_key(material), []).append((i, material, model, share))
    if list(kinds) == [()]:
        return diffuse

    def one(material, model) -> np.ndarray:
        if not _detail_key(material):
            return diffuse

        def detail_of(slot):
            name = material.textures.get(slot)
            return source.pixels(name, model) if name else None

        out = bake(material, diffuse, detail_of, BASE_LARGEST)
        return out if out.shape == diffuse.shape else resized(out, max(diffuse.shape[:2]))

    if len(kinds) == 1:
        (_, material, model, _), = [v[0] for v in kinds.values()]
        return one(material, model)
    groups = sorted(kinds.values(), key=lambda g: -sum(x[3] for x in g))
    out = one(groups[0][0][1], groups[0][0][2]).copy()
    for g in groups[1:]:
        cover = None
        for i, *_ in g:
            m = _texels(diffuse.shape[:2], uv_faces.get(i))
            if m is not None:
                cover = m if cover is None else (cover | m)
        if cover is None or not cover.any():
            continue
        out[cover] = one(g[0][1], g[0][2])[cover]
    return out
