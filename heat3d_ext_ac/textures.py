"""
A track's base-colour textures, for drawing it as it looks in the game.

A track model embeds its textures (DDS mostly: BC1, BC3, BC7 or plain pixels;
now and then a PNG or JPEG). The track's `skins/default` folder may hold newer
copies of some of them by the same file name; the game draws those, so they win.

Each image is decoded with Pillow, made at most `LARGEST` pixels across (the
viewer packs every image of a level into one atlas), and written as JPEG, or as
PNG where its alpha cuts the surface out. An image that cannot be decoded is
counted and left out; its surfaces are drawn in a flat colour instead.
"""

from __future__ import annotations

import hashlib
import io
import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

#: The longest side of an image written into a course.
LARGEST = 512
JPEG_QUALITY = 85

#: Shaders whose surfaces the game cuts out by their texture's alpha.
CUTOUT_SHADERS = ("ksPerPixelAT", "ksTree", "ksGrass", "ksFlags")
#: Words that make a blended material glass rather than a decal.
GLASS_WORDS = ("glass", "vetro", "window", "windscreen", "glas")


def dds_bitmask(raw: bytes) -> np.ndarray | None:
    """An uncompressed DDS whose channels are bit masks (`DDPF_RGB`, 16, 24 or 32 bits a pixel: A4R4G4B4, R5G6B5,
    A1R5G5B5, X8R8G8B8, ...) as RGBA uint8, its first level; None for any other file. Pillow reads some of these as
    black (a layered ground's 16-bit mask came out all zero, so the ground showed its bare white tint)."""
    if len(raw) < 128 or raw[:4] != b"DDS ":
        return None
    h, w = struct.unpack_from("<II", raw, 12)
    flags, fourcc, bits = struct.unpack_from("<I4sI", raw, 80)
    masks = struct.unpack_from("<4I", raw, 92)
    if not flags & 0x40 or fourcc != b"\0\0\0\0" or bits not in (16, 24, 32) or w < 1 or h < 1:
        return None
    size = w * h * bits // 8
    if len(raw) < 128 + size:
        return None
    b = np.frombuffer(raw, np.uint8, size, 128).reshape(-1, bits // 8)
    px = np.zeros(len(b), np.uint32)
    for k in range(bits // 8):
        px |= b[:, k].astype(np.uint32) << (8 * k)
    out = np.empty((len(b), 4), np.uint8)
    for c, m in enumerate(masks):
        if c == 3 and not flags & 0x1:
            m = 0
        if not m:
            out[:, c] = 255 if c == 3 else 0
            continue
        shift = (m & -m).bit_length() - 1
        top = m >> shift
        out[:, c] = np.round(((px & m) >> shift).astype(np.float64) * 255.0 / top).astype(np.uint8)
    return out.reshape(h, w, 4)


def decode(raw: bytes, largest: int = LARGEST) -> np.ndarray | None:
    """RGBA uint8 (h, w, 4), at most `largest` pixels across; None if it cannot be read (bit-mask DDS here, the rest
    by Pillow)."""
    from PIL import Image

    try:
        own = dds_bitmask(raw)
        if own is not None:
            rgba = Image.fromarray(own, "RGBA")
        else:
            with Image.open(io.BytesIO(raw)) as im:
                im.load()
                rgba = im.convert("RGBA")
    except Exception:  # noqa: BLE001 - any decoder failure means "not readable"
        return None
    w, h = rgba.size
    if w < 1 or h < 1:
        return None
    scale = largest / max(w, h)
    if scale < 1:
        # Each channel on its own: Pillow weights an RGBA image's colour by its alpha when it resizes, and a
        # layered ground's mask (its layer weights in all four channels, alpha often 0) came out black.
        size = (max(1, round(w * scale)), max(1, round(h * scale)))
        rgba = Image.merge("RGBA", [band.resize(size, Image.LANCZOS) for band in rgba.split()])
    return np.asarray(rgba, dtype=np.uint8)


def encode(image: np.ndarray, *, alpha: bool) -> tuple[bytes, str]:
    from PIL import Image

    out = io.BytesIO()
    if alpha:
        Image.fromarray(np.ascontiguousarray(image), "RGBA").save(out, format="PNG", optimize=True)
        return out.getvalue(), "image/png"
    Image.fromarray(np.ascontiguousarray(image[:, :, :3]), "RGB").save(out, format="JPEG", quality=JPEG_QUALITY)
    return out.getvalue(), "image/jpeg"


def tiled(detail: np.ndarray, times: float, width: int, height: int) -> np.ndarray:
    """`detail` repeated `times` across a width x height image (as the game samples it at uv x times), RGB float."""
    from PIL import Image

    tw, th = max(1, round(width / times)), max(1, round(height / times))
    if tw < 4 or th < 4:
        return np.broadcast_to(detail[:, :, :3].reshape(-1, 3).mean(axis=0), (height, width, 3)).astype(np.float32)
    # Less than one repeat across the image (a multiplier below 1, e.g. 0.0015): only the corner of the detail
    # that shows, stretched to the image - not the whole detail scaled up to hundreds of thousands of pixels.
    dh, dw = detail.shape[:2]
    cw = dw if tw <= width else max(1, round(dw * width / tw))
    ch = dh if th <= height else max(1, round(dh * height / th))
    ow, oh = min(tw, width), min(th, height)
    small = np.asarray(Image.fromarray(np.ascontiguousarray(detail[:ch, :cw, :3])).resize((ow, oh), Image.BOX),
                       dtype=np.float32)
    reps = (-(-height // oh), -(-width // ow), 1)
    return np.tile(small, reps)[:height, :width]


def resized(image: np.ndarray, width: int, height: int) -> np.ndarray:
    from PIL import Image

    if image.shape[1] == width and image.shape[0] == height:
        return image
    return np.asarray(Image.fromarray(np.ascontiguousarray(image)).resize((width, height), Image.BILINEAR))


def bake(material, diffuse: np.ndarray, detail_of, largest: int = LARGEST, grass=None) -> np.ndarray:
    """
    The base colour the game's shader builds from several textures, baked into
    one image in the diffuse texture's own UV space (RGBA uint8; alpha kept).

    - `ksMultilayer*` (painted ground): the diffuse texture tints four detail
      textures, each tiled `multR`..`multA` times, mixed by the mask's R, G, B
      and A channels: diffuse x sum(mask_c x detail_c).
    - `ksPerPixelMultiMap*` (most objects): where the diffuse texture's alpha is
      low its detail texture, tiled `detailUVMultiplier` times, shows through:
      lerp(detail, diffuse, alpha). A multiplier of 0 is no detail.

    Anything else is the diffuse texture as it is. `detail_of(slot)` gives a
    slot's decoded texture or None. `grass` (sRGB 0-255), when the track grows
    3D grass, colours the ground the game leaves black under it.
    """
    shader = material.shader
    h, w = diffuse.shape[:2]
    if shader.startswith("ksMultilayer"):
        mask = detail_of("txMask")
        if mask is None:
            return diffuse
        width = max(w, min(largest, mask.shape[1]))
        height = max(1, round(width * h / w))
        base = resized(diffuse, width, height).astype(np.float32)
        weights = resized(mask, width, height).astype(np.float32) / 255.0
        total = np.zeros((height, width, 3), np.float32)
        weight = np.zeros((height, width, 1), np.float32)
        for k, c in enumerate("RGBA"):
            detail = detail_of(f"txDetail{c}")
            # A multiplier of 0 samples one spot of the layer everywhere: its average colour stands in.
            times = float(material.values.get(f"mult{c}", 0.0) or 0.0) or 1e9
            if detail is None:
                continue
            total += weights[:, :, k : k + 1] * tiled(detail, times, width, height)
            weight += weights[:, :, k : k + 1]
        if not weight.any():
            return diffuse
        # Where the mask selects no layer the diffuse colour stands alone.
        layer = total + (1.0 - np.clip(weight, 0, 1)) * 255.0
        out = base.copy()
        out[:, :, :3] = base[:, :, :3] * layer / 255.0
        if grass is not None:
            # Ground painted black where the game grows its 3D grass over it
            # (the grass blades are not written: millions of triangles).
            bare = out[:, :, :3].max(axis=2) < 16
            out[bare, :3] = np.asarray(grass, dtype=np.float32) * 0.85
        return np.clip(np.round(out), 0, 255).astype(np.uint8)
    if shader.startswith("ksPerPixelMultiMap"):
        detail = detail_of("txDetail")
        times = float(material.values.get("detailUVMultiplier", 0.0) or 0.0)
        if detail is None or times <= 0:
            return diffuse
        width = max(w, min(largest, 512))
        height = max(1, round(width * h / w))
        base = resized(diffuse, width, height).astype(np.float32)
        a = base[:, :, 3:4] / 255.0
        out = base.copy()
        out[:, :, :3] = base[:, :, :3] * a + tiled(detail, times, width, height) * (1.0 - a)
        out[:, :, 3] = 255.0
        return np.clip(np.round(out), 0, 255).astype(np.uint8)
    return diffuse


@dataclass
class Look:
    """How one material is drawn: its image (or none), alpha mode and colour."""

    image: int | None  # index into Shelf.images
    alpha: str  # OPAQUE | MASK | BLEND
    cutoff: float
    colour: tuple[float, float, float, float]  # RGBA as seen: the texture's average, or a flat colour
    skip: bool = False  # nothing of it would be seen (an all-clear decal)


@dataclass
class Shelf:
    """The images of one course, shared across its model files, each written once."""

    skins: Path | None = None
    largest: int = LARGEST
    images: list[tuple[bytes, str]] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    #: The average colour (sRGB 0-255) of the track's 3D grass, if it grows any.
    grass: tuple[float, float, float] | None = None
    _by_hash: dict[tuple[str, bool], int] = field(default_factory=dict)
    _decoded: dict[str, np.ndarray | None] = field(default_factory=dict)

    def _raw(self, name: str, model) -> bytes | None:
        if self.skins is not None:
            p = self.skins / name
            if not p.is_file():
                # The game matches skin files without regard to case.
                for cand in self.skins.glob("*"):
                    if cand.name.lower() == name.lower():
                        p = cand
                        break
            if p.is_file():
                return p.read_bytes()
        span = model.texture_spans.get(name)
        if span is None or model.data is None:
            return None
        at, size = span
        return bytes(model.data[at : at + size])

    def forget(self) -> None:
        """Drop the decoded pixels (call after each model file; the written images stay)."""
        self._decoded.clear()

    def pixels(self, name: str, model) -> np.ndarray | None:
        key = name
        if key not in self._decoded:
            raw = self._raw(name, model)
            image = decode(raw, self.largest) if raw else None
            if raw and image is None:
                self.failed.append(name)
            self._decoded[key] = image
        return self._decoded[key]

    def add(self, image: np.ndarray, *, alpha: bool) -> int:
        digest = hashlib.sha1(np.ascontiguousarray(image if alpha else image[:, :, :3]).tobytes()).hexdigest()
        key = (f"{image.shape}:{digest}", alpha)
        if key not in self._by_hash:
            self.images.append(encode(image, alpha=alpha))
            self._by_hash[key] = len(self.images) - 1
        return self._by_hash[key]

    def find_grass(self, model) -> None:
        """Note the colour of a model's 3D grass (the `ksGrass` shader), for the ground under it."""
        if self.grass is not None:
            return
        for m in model.materials:
            name = m.textures.get("txDiffuse")
            if m.shader == "ksGrass" and name:
                image = self.pixels(name, model)
                if image is not None:
                    solid = image[:, :, 3] >= 128
                    rgb = image[:, :, :3][solid] if solid.any() else image[:, :, :3].reshape(-1, 3)
                    self.grass = tuple(float(v) for v in rgb.mean(axis=0))  # type: ignore[assignment]
                    return

    def look(self, material, model, fallback: tuple[float, float, float, float]) -> Look:
        """How a kn5 material is drawn."""
        name = material.textures.get("txDiffuse")
        image = self.pixels(name, model) if name else None
        if image is None:
            return Look(None, "OPAQUE", 0.5, fallback)
        image = bake(material, image, lambda slot: self.pixels(material.textures[slot], model) if material.textures.get(slot) else None,
                     self.largest, self.grass)
        a = image[:, :, 3]
        has_holes = bool((a < 128).any())
        rgb = image[:, :, :3].reshape(-1, 3)
        solid = a.reshape(-1) >= 128
        mean = rgb[solid].mean(axis=0) if solid.any() else rgb.mean(axis=0)
        colour = tuple(float(v) for v in mean / 255.0) + (1.0,)
        words = f"{material.name} {material.shader} {name}".lower()
        glass = material.blend == 1 and any(w in words for w in GLASS_WORDS)
        cut = material.alpha_tested or material.shader in CUTOUT_SHADERS or (material.blend in (1, 2) and not glass)
        if glass:
            return Look(self.add(image, alpha=True), "BLEND", 0.5, colour[:3] + (0.45,))
        if cut and has_holes:
            ref = float(material.values.get("ksAlphaRef", 0.0) or 0.0)
            cutoff = ref if 0.05 <= ref <= 0.95 else 0.5
            if not (a >= cutoff * 255).any() or (a >= cutoff * 255).mean() < 0.01:
                return Look(None, "MASK", cutoff, colour, skip=True)
            return Look(self.add(image, alpha=True), "MASK", cutoff, colour)
        return Look(self.add(image, alpha=False), "OPAQUE", 0.5, colour)
