"""
Assetto Corsa replays (`.acreplay`, and the game's unsaved ones in
`Documents/Assetto Corsa/replay/temp`), read into one `heat3d-session` file:
every car of the replay, where it was and what it did, 33 times a second.

The layout was worked out from replays recorded for the purpose, field by
field against what the cars visibly did (the position's own derivative, the
wheels' speed against the tyres' size). Version 16:

- the version (int), the interval between frames in milliseconds (double, 30),
  the weather, the track and its layout (strings: an int length, then bytes);
- the number of cars, the number of frames of the track's own record, the
  frame the recording stopped at, and a count of track objects (0 in every
  replay seen; a replay with track objects is refused, not guessed at);
- per track frame an int;
- per car: the car's folder, the driver's name, nation and team, the skin; the
  number of frames and the number of extra floats per frame; the frames,
  276 bytes plus 4 per extra float each; and a closing int.

In a car's frame (byte offsets):

| at | what |
|---|---|
| 20 | position, 3 float32, world metres |
| 32 | the body's attitude, 3 float16, radians |
| 40 | each wheel's centre, 4 x 3 float32 (FL, FR, RL, RR) |
| 88 | each wheel's attitude, 4 x 3 float16 |
| 184 | velocity, 3 float16, m/s |
| 190 | engine speed, float16, rpm |
| 192 | each wheel's spin, 4 float16, rad/s |
| 224 | each wheel's load, 4 float16, N |
| 252 | fuel, byte, litres |
| 254 | gear, byte: 0 reverse, 1 neutral, 2 first |
| 264, 265 | throttle and brake, bytes, 0..255 |

The steering is not stored as such: it is the front wheels' heading against
the body's, at the wheels, in radians, positive to the right (written
`steerAngle`, and `steer` scaled by the largest the run used).
"""

from __future__ import annotations

import json
import math
import struct
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import __version__

BASE_FRAME = 276
POS = 20
ROT = 32
WHEEL_POS = 40
WHEEL_ROT = 88
VEL = 184
RPM = 190
WHEEL_SPEED = 192
WHEEL_LOAD = 224
FUEL = 252
GEAR = 254
GAS = 264
BRAKE = 265
WHEELS = ("FL", "FR", "RL", "RR")


class Unreadable(ValueError):
    pass


@dataclass
class ReplayCar:
    index: int
    model: str
    driver: str
    nation: str
    team: str
    skin: str
    frames: np.ndarray  # (n, record) uint8
    extra: int


@dataclass
class Replay:
    version: int
    interval_ms: float
    weather: str
    track: str
    layout: str
    track_frames: int
    cars: list[ReplayCar] = field(default_factory=list)

    @property
    def dt(self) -> float:
        return self.interval_ms / 1000.0


class _R:
    def __init__(self, b: bytes):
        self.b = b
        self.o = 0

    def i32(self) -> int:
        if self.o + 4 > len(self.b):
            raise Unreadable("ends early")
        v = struct.unpack_from("<i", self.b, self.o)[0]
        self.o += 4
        return v

    def string(self) -> str:
        n = self.i32()
        if not 0 <= n <= 512 or self.o + n > len(self.b):
            raise Unreadable(f"a name {n} bytes long at {self.o - 4}")
        s = self.b[self.o : self.o + n].decode("utf-8", errors="replace")
        self.o += n
        return s


def read(path: str | Path) -> Replay:
    return parse(Path(path).read_bytes())


def parse(b: bytes) -> Replay:
    r = _R(b)
    version = r.i32()
    if version != 16:
        raise Unreadable(f"replay version {version}; this reader knows version 16")
    interval = struct.unpack_from("<d", b, r.o)[0]
    r.o += 8
    if not 1.0 <= interval <= 1000.0:
        raise Unreadable(f"a frame interval of {interval} ms")
    weather, track, layout = r.string(), r.string(), r.string()
    ncars, nframes, _current, objects = r.i32(), r.i32(), r.i32(), r.i32()
    if not 0 < ncars <= 200 or not 0 <= nframes <= 10_000_000:
        raise Unreadable(f"{ncars} cars, {nframes} frames")
    if objects:
        raise Unreadable(f"{objects} track objects; replays with them are not read yet")
    r.o += 4 * nframes
    out = Replay(version, interval, weather, track, layout, nframes)
    for k in range(ncars):
        model, driver, nation, team, skin = r.string(), r.string(), r.string(), r.string(), r.string()
        n, extra = r.i32(), r.i32()
        if not 0 <= n <= 10_000_000 or not 0 <= extra <= 64:
            raise Unreadable(f"car {k}: {n} frames, {extra} extra values")
        size = BASE_FRAME + 4 * extra
        if r.o + n * size + 4 > len(b):
            raise Unreadable(f"car {k}: its frames run past the end of the file")
        frames = np.frombuffer(b, dtype=np.uint8, count=n * size, offset=r.o).reshape(n, size)
        r.o += n * size
        r.i32()  # closes the car's record
        out.cars.append(ReplayCar(k, model, driver, nation, team, skin, frames, extra))
    # The check that the layout is right: every car's frames end where the next car's name begins.
    for c in out.cars:
        p = c.frames[:, POS : POS + 12].copy().view("<f4")
        if len(p) and (not np.all(np.isfinite(p)) or np.abs(p).max() > 1e6):
            raise Unreadable(f"car {c.index}: positions that are not a track's")
    return out


def _f16(a: np.ndarray, at: int, n: int = 1) -> np.ndarray:
    return a[:, at : at + 2 * n].copy().view("<f2").astype(np.float64)


def _wrap(a: np.ndarray) -> np.ndarray:
    return (a + np.pi) % (2 * np.pi) - np.pi


def channels(car: ReplayCar, dt: float) -> dict[str, np.ndarray]:
    """A car's frames as the viewer's channels."""
    a = car.frames
    n = len(a)
    pos = a[:, POS : POS + 12].copy().view("<f4").astype(np.float64)
    wheels = a[:, WHEEL_POS : WHEEL_POS + 48].copy().view("<f4").astype(np.float64).reshape(n, 4, 3)
    vel = _f16(a, VEL, 3)
    rot = _f16(a, ROT, 3)
    wrot = _f16(a, WHEEL_ROT, 12).reshape(n, 4, 3)
    # Heading from the axles, which no angle convention can flip.
    fwd = (wheels[:, 0] + wheels[:, 1]) / 2 - (wheels[:, 2] + wheels[:, 3]) / 2
    heading = np.arctan2(fwd[:, 0], fwd[:, 2])
    steer = _wrap((wrot[:, 0, 0] + wrot[:, 1, 0]) / 2 - rot[:, 0])
    # Positive to the right, as every lap file has it: the wheels' angle has the
    # sign of the game's own yaw, so it is turned to agree with which way the car
    # turns against its own right side (the left wheels are the first and third).
    left = (wheels[:, 0] + wheels[:, 2]) / 2 - (wheels[:, 1] + wheels[:, 3]) / 2
    unit = fwd / np.maximum(np.linalg.norm(fwd, axis=1, keepdims=True), 1e-9)
    turning_right = -np.einsum("ij,ij->i", np.gradient(unit, axis=0), left)
    moving = np.linalg.norm(vel, axis=1) > 5
    if moving.sum() > 10 and np.std(steer[moving]) > 0 and np.std(turning_right[moving]) > 0:
        if np.corrcoef(steer[moving], turning_right[moving])[0, 1] < 0:
            steer = -steer
    out: dict[str, np.ndarray] = {
        "time": np.arange(n) * dt,
        "x": pos[:, 0],
        "y": pos[:, 1],
        "z": pos[:, 2],
        "speed": np.linalg.norm(vel, axis=1),
        "worldVelX": vel[:, 0],
        "worldVelY": vel[:, 1],
        "worldVelZ": vel[:, 2],
        "yaw": heading,
        "pitch": rot[:, 1],
        "roll": rot[:, 2],
        "rpm": _f16(a, RPM)[:, 0],
        "gear": a[:, GEAR].astype(np.float64) - 1,
        "throttle": a[:, GAS] / 255.0,
        "brake": a[:, BRAKE] / 255.0,
        "fuel": a[:, FUEL].astype(np.float64),
        "steerAngle": steer,
    }
    most = float(np.max(np.abs(steer))) if n else 0.0
    out["steer"] = steer / most if most > 1e-3 else steer
    spin = _f16(a, WHEEL_SPEED, 4)
    load = _f16(a, WHEEL_LOAD, 4)
    for k, w in enumerate(WHEELS):
        out[f"wheelSpeed.{w}"] = spin[:, k]
        out[f"wheelLoad.{w}"] = load[:, k]
        for axis, col in zip("XYZ", range(3)):
            out[f"wheel{axis}.{w}"] = wheels[:, k, col]
    d = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(pos, axis=0), axis=1))]
    out["distance"] = d
    return out


def cut(ch: dict[str, np.ndarray], gate: tuple[tuple[float, float, float], tuple[float, float, float]] | None,
        minimum: float = 300.0) -> list[tuple[int, int, bool, float]]:
    """
    Where a run crosses the start and finish line (`gate`: its two ends), as (from, to, complete, frames) pieces.
    `frames`: how long it took in frames, from where the line was crossed between two of them: frames are 30 ms apart,
    and laps are told apart by thousandths.
    """
    n = len(ch["x"])
    if gate is None or n < 2:
        return [(0, n - 1, False, float(n - 1))]
    (ax, _, az), (bx, _, bz) = gate
    x, z = ch["x"], ch["z"]
    # Which side of the line each sample is on, and whether it is within the gate's span.
    side = (bx - ax) * (z - az) - (bz - az) * (x - ax)
    along = ((x - ax) * (bx - ax) + (z - az) * (bz - az)) / max(1e-9, (bx - ax) ** 2 + (bz - az) ** 2)
    crossings = [i + 1 for i in range(n - 1) if side[i] < 0 <= side[i + 1] and -0.25 <= along[i] <= 1.25]
    if not crossings:
        crossings = [i + 1 for i in range(n - 1) if side[i] > 0 >= side[i + 1] and -0.25 <= along[i] <= 1.25]
    bounds = [0, *crossings, n - 1]
    at = [0.0, *(i - float(side[i] / (side[i] - side[i - 1])) for i in crossings), float(n - 1)]
    out = []
    for k in range(len(bounds) - 1):
        a, b = bounds[k], bounds[k + 1]
        if b <= a:
            continue
        complete = 0 < k < len(bounds) - 2
        if complete or ch["distance"][b] - ch["distance"][a] >= minimum:
            out.append((a, b, complete, at[k + 1] - at[k]))
    return out


def _clean(v: float, digits: int = 4):
    return round(float(v), digits) if math.isfinite(v) else None


def _lap_doc(ch: dict[str, np.ndarray], a: int, b: int, complete: bool, number: int, seconds: float) -> dict:
    cols = {}
    for name, values in ch.items():
        part = values[a : b + 1]
        if name in ("time", "distance"):
            part = part - part[0]
        cols[name] = [_clean(v) for v in part]
    return {
        "format": "heat3d-lap",
        "version": 1,
        "lap": {"number": number, "seconds": round(seconds, 3), "complete": complete,
                "metres": round(float(ch["distance"][b] - ch["distance"][a]), 1),
                # On the clock of `others`: a short piece before the first lap, such as the wait on the grid, is no lap.
                "start": round(float(ch["time"][a]), 3)},
        "meta": {"discipline": "circuit", "source": "replay"},
        "units": {"time": "s", "distance": "m", "speed": "m/s", "steerAngle": "rad at the wheels", "wheelLoad": "N",
                  "wheelSpeed": "rad/s", "fuel": "l"},
        "channels": cols,
    }


def session(replay: Replay, *, gate=None, names: dict[str, str] | None = None, player: int = 0) -> dict:
    """The replay as one `heat3d-session`: the player's car as laps, every other car under `others`."""
    names = names or {}
    laps = []
    others = []
    for car in replay.cars:
        ch = channels(car, replay.dt)
        if len(ch["x"]) < 2:
            continue
        info = {"id": car.model, "name": names.get(car.model, car.model), "skin": car.skin}
        if car.index == player:
            for number, (a, b, complete, frames) in enumerate(cut(ch, gate)):
                doc = _lap_doc(ch, a, b, complete, number, frames * replay.dt)
                doc["car"] = dict(info, driver=car.driver)
                laps.append(doc)
        else:
            cols = {k: [_clean(v) for v in vals] for k, vals in ch.items()}
            others.append({"id": str(car.index), "car": dict(info, name=car.driver or info["name"], model=info["name"]),
                           "meta": {"discipline": "circuit", "source": "replay"}, "channels": cols})
    return {
        "format": "heat3d-session",
        "version": 1,
        "game": "assetto-corsa",
        "track": replay.track,
        "layout": replay.layout,
        "car": {"id": replay.cars[player].model, "name": names.get(replay.cars[player].model, replay.cars[player].model)} if replay.cars else {},
        "recordedAt": None,
        "source": {"kind": "acreplay", "version": replay.version, "intervalMs": replay.interval_ms, "weather": replay.weather,
                   "cars": len(replay.cars), "reader": __version__,
                   "convertedAt": datetime.now(timezone.utc).isoformat(timespec="seconds")},
        "laps": laps,
        "others": others,
    }


def convert(path: Path, out: Path, *, install: Path | None = None, log=print) -> Path:
    """One replay into one session file, its track's start line and its cars' names from the install when there is one."""
    rep = read(path)
    gate = None
    names: dict[str, str] = {}
    if install is not None:
        from . import cars as cars_mod
        from . import track as track_mod

        lay = track_mod.find_layout(install, rep.track, rep.layout)
        if lay is not None:
            gate = start_gate(lay)
        for c in {c.model for c in rep.cars}:
            ui = install / "content" / "cars" / c / "ui" / "ui_car.json"
            if ui.is_file():
                names[c] = cars_mod.Car(c, ui.parent.parent, cars_mod.read_json(ui)).name
    doc = session(rep, gate=gate, names=names)
    if out.suffix.lower() != ".json":
        out = out / (path.name.removesuffix(".acreplay") + ".session.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    laps = sum(1 for l in doc["laps"] if l["lap"]["complete"])
    log(f"wrote {out.name}: {len(rep.cars)} cars, {len(rep.cars[0].frames) if rep.cars else 0} frames each, "
        f"{laps} complete laps of the player's car{'' if gate else ' (no start line without the track: one run per car)'}")
    return out


def start_gate(layout) -> tuple | None:
    """The start and finish line's ends from a track's models (AC_TIME_0_L / _R), or None."""
    from . import kn5

    for p, offset in layout.models():
        try:
            m = kn5.read(p, meshes=False)
        except kn5.Unreadable:
            continue
        left, right = m.dummy("AC_TIME_0_L"), m.dummy("AC_TIME_0_R")
        if left and right:
            o = np.asarray(offset)
            return (tuple(np.asarray(left.position) + o), tuple(np.asarray(right.position) + o))
    return None


def is_replay(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(12)
    except OSError:
        return False
    return len(head) == 12 and struct.unpack_from("<i", head, 0)[0] == 16 and 1.0 <= struct.unpack_from("<d", head, 4)[0] <= 1000.0


def write_test_replay(path: Path, cars: list[tuple[str, str, np.ndarray]], *, interval_ms: float = 30.0, track: str = "test_track") -> None:
    """A replay laid out as version 16, for tests: `cars` are (model, driver, positions (n, 3))."""

    def s(t: str) -> bytes:
        raw = t.encode()
        return struct.pack("<i", len(raw)) + raw

    n = max(len(p) for _, _, p in cars)
    out = bytearray(struct.pack("<i", 16) + struct.pack("<d", interval_ms) + s("3_clear") + s(track) + s(""))
    out += struct.pack("<4i", len(cars), n, n, 0) + struct.pack(f"<{n}i", *([20800] * n))
    for model, driver, positions in cars:
        out += s(model) + s(driver) + s("") + s("") + s("00_skin") + struct.pack("<ii", len(positions), 3)
        p = np.asarray(positions, dtype=np.float64)
        v = np.gradient(p, axis=0) / (interval_ms / 1000.0)
        for i in range(len(p)):
            rec = bytearray(BASE_FRAME + 12)
            heading = math.atan2(v[i, 0], v[i, 2]) if np.linalg.norm(v[i]) > 0 else 0.0
            struct.pack_into("<3f", rec, POS, *p[i])
            fx, fz = math.sin(heading), math.cos(heading)
            for k, (lon, lat) in enumerate(((1.2, -0.8), (1.2, 0.8), (-1.2, -0.8), (-1.2, 0.8))):
                struct.pack_into("<3f", rec, WHEEL_POS + 12 * k, p[i, 0] + fx * lon + fz * lat, p[i, 1], p[i, 2] + fz * lon - fx * lat)
            struct.pack_into("<3e", rec, VEL, *v[i])
            struct.pack_into("<e", rec, RPM, 6000.0)
            rec[GEAR] = 4
            rec[GAS] = 255
            out += rec
        out += struct.pack("<i", 0)
    Path(path).write_bytes(bytes(out))
