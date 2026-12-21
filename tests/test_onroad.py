"""A lap against its track's own road, and the names a road goes by, on the made-up install."""

import json

import numpy as np
import pytest

from heat3d_ext_ac import cli, kn5, track
from heat3d_ext_ac.onroad import FILLED, Road, check, road_triangles
from tests.fixtures import grid, make_install, ring


@pytest.fixture()
def install(tmp_path):
    return make_install(tmp_path)


def session(p, **more):
    lap = {"lap": {"number": 1, "complete": True}, "channels": {"x": p[:, 0].tolist(), "y": (p[:, 1] + 0.3).tolist(), "z": p[:, 2].tolist()}}
    return {"format": "heat3d-session", "track": "test_ring", "layout": "full", "laps": [lap], **more}


def test_keys_with_dashes_and_digits_are_the_road_they_name():
    keys = {"TRM-BRC": {"IS_VALID_TRACK": "1"}, "MONZA-ASPH": {"IS_VALID_TRACK": "1"}, "PEN-ASPH-A": {"IS_VALID_TRACK": "0"}, "3DIMP": {"IS_VALID_TRACK": "1"},
            "ROAD": {"IS_VALID_TRACK": "1"}, "CNC_OU": {"IS_VALID_TRACK": "0"}}
    names = {"06TRM-BRC-004": "ground:road", "17MONZA-ASPH": "ground:road", "01PEN-ASPH-A.001": "ground:terrain", "013DIMP": "ground:road", "1ROAD_main": "ground:road",
             "16CNC_OU": "ground:terrain", "2KERB_t1": "ground:kerbs", "3WALL-x": "structure:barriers", "9XYZ-1": None, "tree_01": None, "12": None, "1-x": None}
    assert {n: track.category(n, keys) for n in names} == names


def test_a_lap_on_the_road_and_one_beside_it(install):
    road = Road(road_triangles(track.find_layout(install, "test_ring", "full")))
    line = ring()
    (r,) = check(session(line), road)
    assert r.on == 100 and r.above == pytest.approx(0.3, abs=1e-6)
    # 40 m to one side: only the part over the square of road (x up to 120) is on it.
    away = line + (40, 0, 0)
    (r,) = check(session(away), road)
    assert r.on == pytest.approx(100 * np.mean(away[:, 0] <= 120), abs=0.3)
    (r,) = check(session(line + (5000, 0, -5000)), road)
    assert r.on == 0 and np.isnan(r.above)


def test_of_two_roads_over_each_other_the_nearest_counts():
    def flat(y):
        pos, tri = grid(-10, 10, -10, 10, y)
        return np.asarray(pos, dtype=float)[np.asarray(tri).reshape(-1)].reshape(-1, 3, 3)

    road = Road(np.concatenate([flat(0.0), flat(6.0), np.zeros((1, 3, 3))]))
    got = road.under(np.array([[1.0, 0.4, 1.0], [1.0, 6.4, 1.0], [30.0, 0, 0], [-1e6, 0, 0]]))
    assert got[:2].tolist() == [0.0, 6.0] and np.isnan(got[2:]).all()


def test_the_command_ends_with_1_when_a_lap_is_beside_the_road(install, tmp_path, capsys):
    good, bad = tmp_path / "good.json", tmp_path / "bad.json"
    good.write_text(json.dumps(session(ring())), encoding="utf-8")
    bad.write_text(json.dumps(session(ring() + (40, 0, 0))), encoding="utf-8")
    at = ["--install", str(install)]
    assert cli.main(["check-lap", str(good), *at]) == 0 and "100.0 % on the road" in capsys.readouterr().out
    assert cli.main(["check-lap", str(good), str(bad), *at]) == 1 and "LOW" in capsys.readouterr().out
    assert cli.main(["check-lap", str(good), "--track", "nowhere", *at]) == 2


def test_a_track_without_road_says_so(install, tmp_path):
    lay = track.find_layout(install, "test_ring", "full")
    kn5.write(lay.root / "test_ring.kn5", [("mesh", "tree_01", *grid(0, 1, 0, 1), 0)])
    with pytest.raises(kn5.Unreadable, match="no road"):
        road_triangles(lay)


def test_a_lap_without_height_gets_the_roads(install, tmp_path, capsys):
    line = ring()
    doc = session(line)
    lap = doc["laps"][0]
    lap["channels"]["y"] = [7.0] * len(line)  # whatever stood there is replaced
    lap["meta"] = {"height": "not recorded"}
    kept = session(line)  # a height of its own is never touched
    f, g = tmp_path / "no-height.json", tmp_path / "own.json"
    f.write_text(json.dumps(doc), encoding="utf-8")
    g.write_text(json.dumps(kept), encoding="utf-8")
    assert cli.main(["check-lap", str(f), str(g), "--set-height", "--install", str(install)]) == 0
    out = json.loads(f.read_text(encoding="utf-8"))["laps"][0]
    # The road, and the kerb (2 cm up) where the ring crosses it.
    assert np.allclose(out["channels"]["y"], line[:, 1], atol=0.021) and out["meta"]["height"] == FILLED
    assert json.loads(g.read_text(encoding="utf-8")) == kept
    assert "height taken from the road" in capsys.readouterr().out
