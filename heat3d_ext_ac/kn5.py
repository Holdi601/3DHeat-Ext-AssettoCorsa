"""
The model files of Assetto Corsa (`.kn5`): tracks and cars, read from the user's
own install.

A file is `sc6969`, a version, the textures it embeds, its materials and a tree
of nodes. A node is a transform (a 4x4 matrix), a mesh (vertices, 16-bit
indices, a material) or a skinned mesh (the same with bones). Positions are in
the node's frame; a node's world matrix is its own times its parent's (row
vectors, translation in the last row). The format is the one the game's own
SDK tools write and that community importers have described for years.

Only plain files are read. A file that is not laid out this way - one protected
by its author, or anything else - is reported as unreadable and skipped; this
reader never tries to undo a protection. Embedded textures are skipped over
unread; where each one lies in the file is kept (`texture_spans`), so a caller
can look at one (`cars.py` takes a material's average colour from it,
`textures.py` a track's images).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

MAGIC = b"sc6969"

IDENTITY = np.eye(4, dtype=np.float64)


class Unreadable(ValueError):
    """Not a plain KN5 this reader can follow."""


@dataclass
class Material:
    name: str
    shader: str
    textures: dict[str, str] = field(default_factory=dict)
    #: ksDiffuse and the like, by name.
    values: dict[str, float] = field(default_factory=dict)
    #: The alpha blend mode: 0 opaque, 1 blended (glass and the like), 2 alpha to coverage.
    blend: int = 0
    #: Whether the game cuts the surface out where its texture's alpha is low (fences, leaves).
    alpha_tested: bool = False


@dataclass
class Mesh:
    name: str
    #: The chain of node names from the root to this mesh's parent.
    path: tuple[str, ...]
    world: np.ndarray  # 4x4, row vectors
    positions: np.ndarray  # (n, 3) float32, in the node's frame
    indices: np.ndarray  # (m, 3) uint32
    material: int
    #: (n, 3) unit normals in the node's frame, or None.
    normals: np.ndarray | None = None
    visible: bool = True
    renderable: bool = True
    skinned: bool = False
    lod_out: float = 0.0
    #: (n, 2) texture coordinates (v down, as glTF), or None.
    uvs: np.ndarray | None = None
    #: The distance from which the game draws this mesh (0: from close up).
    lod_in: float = 0.0

    def world_positions(self) -> np.ndarray:
        p = np.c_[self.positions.astype(np.float64), np.ones(len(self.positions))]
        return (p @ self.world)[:, :3]

    def world_normals(self) -> np.ndarray | None:
        if self.normals is None:
            return None
        n = self.normals.astype(np.float64) @ self.world[:3, :3]
        return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)


@dataclass
class Dummy:
    name: str
    path: tuple[str, ...]
    world: np.ndarray

    @property
    def position(self) -> tuple[float, float, float]:
        return tuple(float(v) for v in self.world[3, :3])  # type: ignore[return-value]


@dataclass
class Model:
    version: int
    textures: list[tuple[str, int]]
    materials: list[Material]
    meshes: list[Mesh]
    dummies: list[Dummy]
    #: Texture name -> (offset, length) of its bytes in the file read.
    texture_spans: dict[str, tuple[int, int]] = field(default_factory=dict)
    #: The file's bytes, when the caller asked to keep them (`read(..., keep=True)`).
    data: bytes | None = None

    def dummy(self, name: str) -> Dummy | None:
        for d in self.dummies:
            if d.name == name:
                return d
        return None


class _Reader:
    def __init__(self, data: bytes):
        self.b = data
        self.o = 0

    def take(self, n: int) -> bytes:
        if n < 0 or self.o + n > len(self.b):
            raise Unreadable(f"runs past the end of the file at {self.o}")
        out = self.b[self.o : self.o + n]
        self.o += n
        return out

    def skip(self, n: int) -> None:
        if n < 0 or self.o + n > len(self.b):
            raise Unreadable(f"runs past the end of the file at {self.o}")
        self.o += n

    def i32(self) -> int:
        return struct.unpack("<i", self.take(4))[0]

    def u8(self) -> int:
        return self.take(1)[0]

    def f32(self, n: int = 1):
        v = struct.unpack(f"<{n}f", self.take(4 * n))
        return v[0] if n == 1 else v

    def string(self) -> str:
        n = self.i32()
        if not 0 <= n <= 4096:
            raise Unreadable(f"a name {n} bytes long at {self.o - 4}")
        return self.take(n).decode("utf-8", errors="replace")

    def count(self, limit: int, what: str) -> int:
        n = self.i32()
        if not 0 <= n <= limit:
            raise Unreadable(f"{n} {what} at {self.o - 4}")
        return n


def read(path: str | Path, *, meshes: bool = True, keep: bool = False) -> Model:
    """A KN5 file; `meshes=False` keeps the nodes and dummies but not the geometry, `keep` the file's bytes."""
    import mmap

    if keep:
        data = Path(path).read_bytes()
        if not data:
            raise Unreadable("an empty file")
        model = parse(data, meshes=meshes)
        model.data = data
        return model
    with open(path, "rb") as f:
        if Path(path).stat().st_size == 0:
            raise Unreadable("an empty file")
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as view:
            return parse(view, meshes=meshes)


def is_plain(path: str | Path) -> bool:
    """Whether a file starts as a plain KN5 does (cheap; reads 16 bytes)."""
    with open(path, "rb") as f:
        head = f.read(10)
    if len(head) < 10 or head[:6] != MAGIC:
        return False
    version = struct.unpack("<i", head[6:10])[0]
    return 1 <= version <= 6


def parse(data, *, meshes: bool = True) -> Model:
    r = _Reader(data)
    if r.take(6) != MAGIC:
        raise Unreadable("not a plain KN5 (no sc6969 header)")
    version = r.i32()
    if not 1 <= version <= 6:
        raise Unreadable(f"version {version}")
    if version > 5:
        r.i32()  # a field the newer files carry and nothing here needs
    textures = []
    spans: dict[str, tuple[int, int]] = {}
    for _ in range(r.count(100_000, "textures")):
        r.i32()  # kind
        name = r.string()
        size = r.count(1 << 30, "texture bytes")
        spans[name] = (r.o, size)
        r.skip(size)
        textures.append((name, size))
    materials = []
    for _ in range(r.count(100_000, "materials")):
        m = Material(r.string(), r.string())
        m.blend = r.u8()
        m.alpha_tested = bool(r.u8())
        r.i32()  # depth mode
        for _ in range(r.count(10_000, "material values")):
            name = r.string()
            m.values[name] = r.f32()
            r.take(36)  # the value as 2, 3 and 4 floats
        for _ in range(r.count(1_000, "texture slots")):
            sampler = r.string()
            r.i32()  # slot
            m.textures[sampler] = r.string()
        materials.append(m)
    out_meshes: list[Mesh] = []
    dummies: list[Dummy] = []
    # Depth-first, as the file stores the tree: (parent world, path, children left).
    stack: list[tuple[np.ndarray, tuple[str, ...], int]] = [(IDENTITY, (), 1)]
    while stack:
        parent, path, left = stack.pop()
        if left == 0:
            continue
        stack.append((parent, path, left - 1))
        kind = r.i32()
        name = r.string()
        children = r.count(1_000_000, "children")
        r.u8()  # active
        world = parent
        if kind == 1:
            local = np.array(r.f32(16), dtype=np.float64).reshape(4, 4)
            world = local @ parent
            dummies.append(Dummy(name, path, world))
        elif kind in (2, 3):
            r.u8()  # casts shadows
            visible = bool(r.u8())
            r.u8()  # transparent
            if kind == 3:
                for _ in range(r.count(10_000, "bones")):
                    r.string()
                    r.take(64)
            n = r.count(10_000_000, "vertices")
            stride = 44 if kind == 2 else 76
            raw = r.take(n * stride)
            m = r.count(100_000_000, "indices")
            idx = r.take(m * 2)
            material = r.i32()
            r.i32()  # layer
            lod_in = r.f32()
            lod_out = r.f32()
            renderable = True
            if kind == 2:
                r.take(16)  # bounding sphere
                renderable = bool(r.u8())
            if meshes and n and m >= 3:
                table = np.frombuffer(bytes(raw), dtype="<f4").reshape(n, stride // 4)
                verts = table[:, :3].copy()
                normals = table[:, 3:6].copy()
                uvs = table[:, 6:8].copy()
                tri = np.frombuffer(bytes(idx), dtype="<u2")[: m - m % 3].astype(np.uint32).reshape(-1, 3)
                if tri.size and int(tri.max()) >= n:
                    raise Unreadable(f"mesh {name}: an index past its vertices")
                out_meshes.append(Mesh(name, path, parent, verts, tri, material, normals, visible, renderable, kind == 3, lod_out, uvs, lod_in))
        else:
            raise Unreadable(f"node kind {kind} at {r.o}")
        if children:
            stack.append((world, path + (name,), children))
    if r.o != len(data):
        raise Unreadable(f"{len(data) - r.o} bytes after the last node")
    return Model(version, textures, materials, out_meshes, dummies, spans)


# ---------------------------------------------------------------- for tests


def write(path: str | Path, nodes: list, *, materials: list | None = None, version: int = 5, textures: dict[str, bytes] | None = None) -> None:
    """
    A plain KN5 from a simple tree, for tests: `nodes` are ("dummy", name,
    matrix16, children) or ("mesh", name, positions, triangles, material[,
    options]) with options {"uvs": [(u, v)...], "renderable": bool, "visible": bool}.
    A material is a name, or (name, shader, diffuse texture or "", blend mode[,
    alpha tested[, {slot: texture} | {value name: float}]]); `textures` are embedded by name.
    """

    def s(text: str) -> bytes:
        raw = text.encode()
        return struct.pack("<i", len(raw)) + raw

    out = bytearray(MAGIC + struct.pack("<i", version))
    if version > 5:
        out += struct.pack("<i", 0)
    out += struct.pack("<i", len(textures or {}))
    for name, raw in (textures or {}).items():
        out += struct.pack("<i", 1) + s(name) + struct.pack("<i", len(raw)) + raw
    mats = [m if isinstance(m, tuple) else (m, "ksPerPixel", "", 0) for m in (materials or ["default"])]
    out += struct.pack("<i", len(mats))
    for name, shader, texture, blend, *more in mats:
        tested = bool(more[0]) if more else False
        extra = more[1] if len(more) > 1 else {}
        values = {"ksDiffuse": 0.4, **{k: v for k, v in extra.items() if not isinstance(v, str)}}
        slots = {"txDiffuse": texture} if texture else {}
        slots.update({k: v for k, v in extra.items() if isinstance(v, str)})
        out += s(name) + s(shader) + bytes([blend, int(tested)]) + struct.pack("<i", 0)
        out += struct.pack("<i", len(values))
        for key, value in values.items():
            out += s(key) + struct.pack("<f", value) + bytes(36)
        out += struct.pack("<i", len(slots))
        for k, (slot, tex) in enumerate(slots.items()):
            out += s(slot) + struct.pack("<i", k) + s(tex)

    def node(n) -> bytes:
        if n[0] == "dummy":
            _, name, matrix, children = n
            b = struct.pack("<i", 1) + s(name) + struct.pack("<i", len(children)) + bytes([1])
            b += struct.pack("<16f", *matrix)
            return b + b"".join(node(c) for c in children)
        _, name, positions, triangles, material, *more = n
        opt = more[0] if more else {}
        uvs = opt.get("uvs") or [(0.0, 0.0)] * len(positions)
        b = struct.pack("<i", 2) + s(name) + struct.pack("<i", 0) + bytes([1]) + bytes([1, int(opt.get("visible", True)), 0])
        b += struct.pack("<i", len(positions))
        for p, uv in zip(positions, uvs):
            b += struct.pack("<3f3f2f3f", *p, 0, 1, 0, *uv, 1, 0, 0)
        flat = [i for t in triangles for i in t]
        b += struct.pack("<i", len(flat)) + struct.pack(f"<{len(flat)}H", *flat)
        b += struct.pack("<iiff", material, 0, 0.0, 1e6) + struct.pack("<4f", 0, 0, 0, 1) + bytes([int(opt.get("renderable", True))])
        return b

    out += node(("dummy", "root", list(IDENTITY.flatten()), nodes))
    Path(path).write_bytes(bytes(out))
