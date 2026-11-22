"""
The AI lines of an Assetto Corsa track (`ai/fast_lane.ai`, the racing line;
`ai/pit_lane.ai`, the way through the pits).

A file is a version (7 in the files the game's tools write), the number of
points, a lap time and a sample count, then per point its position, the
distance along the line and an id (20 bytes); then, per point again, 18
floats the game's AI drives by: the speed, throttle and brake it plans there,
the curve's radius, the room to the left and right of the line, the camber,
the direction, the ground's normal, the length, the forward vector, a tag and
the grade.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

EXTRA = ("speed", "gas", "brake", "latG", "radius", "sideLeft", "sideRight", "camber", "direction",
         "normalX", "normalY", "normalZ", "length", "forwardX", "forwardY", "forwardZ", "tag", "grade")


class Unreadable(ValueError):
    pass


@dataclass
class Line:
    version: int
    positions: np.ndarray  # (n, 3)
    distance: np.ndarray  # (n,) metres along the line
    extra: dict[str, np.ndarray]

    @property
    def length(self) -> float:
        return float(self.distance[-1]) if len(self.distance) else 0.0

    def edges(self) -> tuple[np.ndarray, np.ndarray] | None:
        """The track's left and right edges, from the room either side of the line."""
        if "sideLeft" not in self.extra:
            return None
        p = self.positions
        fwd = np.gradient(p, axis=0)
        fwd[:, 1] = 0
        n = np.linalg.norm(fwd, axis=1, keepdims=True)
        fwd = np.divide(fwd, n, out=np.zeros_like(fwd), where=n > 0)
        # Sideways on the ground: forward x up.
        side = np.c_[fwd[:, 2], np.zeros(len(p)), -fwd[:, 0]]
        left = p + side * self.extra["sideLeft"][:, None]
        right = p - side * self.extra["sideRight"][:, None]
        return left, right


def read(path: str | Path) -> Line:
    return parse(Path(path).read_bytes())


def parse(data: bytes) -> Line:
    if len(data) < 16:
        raise Unreadable("too short for an AI line")
    version, count, _lap_ms, _samples = struct.unpack_from("<4i", data, 0)
    if not 0 < count < 10_000_000 or 16 + count * 20 > len(data):
        raise Unreadable(f"{count} points do not fit the file")
    pts = np.frombuffer(data, dtype=np.uint8, count=count * 20, offset=16).reshape(count, 20)
    positions = pts[:, :12].copy().view("<f4").astype(np.float64)
    distance = pts[:, 12:16].copy().view("<f4")[:, 0].astype(np.float64)
    extra: dict[str, np.ndarray] = {}
    at = 16 + count * 20
    if at + 4 <= len(data):
        n = struct.unpack_from("<i", data, at)[0]
        if n == count and at + 4 + n * 72 <= len(data):
            table = np.frombuffer(data, dtype="<f4", count=n * 18, offset=at + 4).reshape(n, 18).astype(np.float64)
            extra = {name: table[:, k] for k, name in enumerate(EXTRA)}
    if not np.all(np.isfinite(positions)):
        raise Unreadable("positions that are not numbers")
    return Line(version, positions, distance, extra)


def write(path: str | Path, positions, *, sides: float = 6.0, speed: float = 40.0) -> None:
    """An AI line file for tests, laid out as the game's are."""
    p = np.asarray(positions, dtype=np.float64)
    d = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    out = bytearray(struct.pack("<4i", 7, len(p), 0, 0))
    for i, (q, dist) in enumerate(zip(p, d)):
        out += struct.pack("<4fi", *q, dist, i)
    out += struct.pack("<i", len(p))
    for q, dist in zip(p, d):
        row = [speed, 1, 0, 0, 100, sides, sides, 0, 0, 0, 1, 0, dist, 1, 0, 0, 0, 0]
        out += struct.pack("<18f", *row)
    Path(path).write_bytes(bytes(out))
