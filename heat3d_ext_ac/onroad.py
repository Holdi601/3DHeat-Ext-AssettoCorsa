"""
Whether a lap lies on its track: for every sample, is there road under the car?

The road is the game's own: the track's physical surfaces (`1ROAD_...`,
`2KERB_...`, by the names `data/surfaces.ini` explains), which a course is made
from too, so a lap that lies on them lies on the course. A lap whose coordinates
are turned, mirrored or of another layout shows at once.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import kn5
from .track import Layout, category, surface_keys

#: Metres; the squares the triangles are sorted into.
CELL = 4.0


def road_triangles(layout: Layout) -> np.ndarray:
    """The track's road and kerbs, (n, 3 corners, xyz), in the game's world."""
    keys = surface_keys(layout)
    found = []
    for path, at in layout.models():
        for mesh in kn5.read(path).meshes:
            if category(mesh.name, keys) in ("ground:road", "ground:kerbs"):
                p = mesh.world_positions() + np.asarray(at, dtype=np.float64)
                found.append(p[np.asarray(mesh.indices).reshape(-1)].reshape(-1, 3, 3))
    if not found:
        raise kn5.Unreadable("no road among the track's surfaces")
    return np.concatenate(found)


class Road:
    def __init__(self, triangles: np.ndarray):
        flat = triangles[:, :, [0, 2]]
        area = (flat[:, 1, 0] - flat[:, 0, 0]) * (flat[:, 2, 1] - flat[:, 0, 1]) - (flat[:, 2, 0] - flat[:, 0, 0]) * (flat[:, 1, 1] - flat[:, 0, 1])
        self.tri = tri = triangles[np.abs(area) > 1e-9]  # nothing stands on an upright triangle
        lo, hi = tri[:, :, [0, 2]].min(1), tri[:, :, [0, 2]].max(1)
        self.origin = lo.min(0) - CELL
        a, b = ((lo - self.origin) // CELL).astype(np.int64), ((hi - self.origin) // CELL).astype(np.int64)
        self.wide = int(b[:, 1].max()) + 2
        nx, nz = (b - a + 1).T
        n = nx * nz
        k = np.repeat(np.arange(len(tri)), n)
        inside = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
        cell = (a[k, 0] + inside // nz[k]) * self.wide + a[k, 1] + inside % nz[k]
        order = np.argsort(cell, kind="stable")
        self.cells, self.start, self.count = np.unique(cell[order], return_index=True, return_counts=True)
        self.members = k[order]

    def under(self, points: np.ndarray, chunk: int = 20000) -> np.ndarray:
        """The road's height at each point (x, y, z), of several the one nearest to it; NaN where there is no road."""
        out = np.full(len(points), np.nan)
        for s in range(0, len(points), chunk):
            q = points[s:s + chunk]
            g = ((q[:, [0, 2]] - self.origin) // CELL).astype(np.int64)
            cell = np.where((g >= 0).all(1) & (g[:, 1] < self.wide), g[:, 0] * self.wide + g[:, 1], -1)
            at = np.minimum(np.searchsorted(self.cells, cell), len(self.cells) - 1)
            n = np.where(self.cells[at] == cell, self.count[at], 0)
            i = np.repeat(np.arange(len(q)), n)
            a, b, c = (self.tri[self.members[np.repeat(self.start[at], n) + np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)]][:, k] for k in range(3))
            x, z = q[i, 0], q[i, 2]
            d = (b[:, 2] - c[:, 2]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 2] - c[:, 2])
            u = ((b[:, 2] - c[:, 2]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (z - c[:, 2])) / d
            v = ((c[:, 2] - a[:, 2]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (z - c[:, 2])) / d
            hit = (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)
            i, y = i[hit], (u * a[:, 1] + v * b[:, 1] + (1 - u - v) * c[:, 1])[hit]
            order = np.lexsort((np.abs(y - q[i, 1]), i))
            if len(order):
                first = order[np.r_[True, np.diff(i[order]) > 0]]
                out[s + i[first]] = y[first]
        return out


@dataclass
class Result:
    lap: dict
    #: Percent of the samples with road under the car's centre.
    on: float
    #: How far the centre is above the road, metres (the median).
    above: float


def check(doc: dict, road: Road) -> list[Result]:
    """Every lap of a lap or session file."""
    out = []
    for lap in doc["laps"] if doc.get("format") == "heat3d-session" else [doc]:
        ch = lap["channels"]
        p = np.column_stack([np.array(ch[k], dtype=np.float64) for k in "xyz"])
        p = p[np.isfinite(p).all(1)]
        y = road.under(p)
        on = np.isfinite(y)
        out.append(Result(lap.get("lap", {}), 100.0 * float(on.mean()) if len(p) else 0.0, float(np.median(p[on, 1] - y[on])) if on.any() else float("nan")))
    return out


#: What a lap's `meta.height` says once its height was taken from the road.
FILLED = "the road under the car (heat3d-ac check-lap --set-height)"


def set_height(doc: dict, road: Road) -> int:
    """Laps recorded without a height (`meta.height`: `not recorded`) get the road's height under them; how many did."""
    done = 0
    for lap in doc["laps"] if doc.get("format") == "heat3d-session" else [doc]:
        if (lap.get("meta") or {}).get("height") != "not recorded":
            continue
        ch = lap["channels"]
        p = np.column_stack([np.array(ch[k], dtype=np.float64) for k in "xyz"])
        y = road.under(p)
        if not np.isfinite(y).any():
            continue
        # Where two roads lie above each other, the one nearest the height the lap had a moment ago.
        known = np.isfinite(y)
        i = np.arange(len(y))
        p[:, 1] = np.interp(i, i[known], y[known])
        y = road.under(p)
        known = np.isfinite(y)
        if known.any():
            p[:, 1] = np.interp(i, i[known], y[known])
        ch["y"] = [round(float(v), 3) for v in p[:, 1]]
        lap["meta"] = {**lap.get("meta", {}), "height": FILLED}
        done += 1
    return done
