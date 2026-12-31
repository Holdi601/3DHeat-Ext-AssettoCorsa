"""The readers and exports on a made-up install (tests/fixtures.py) and made-up replays."""

from __future__ import annotations

import gzip
import json
import struct

import numpy as np
import pytest

from heat3d_ext_ac import ai, cars, cli, kn5, replay, track
from heat3d_ext_ac.others import pak_info
from tests.fixtures import make_install, ring


@pytest.fixture()
def install(tmp_path):
    return make_install(tmp_path)


def test_kn5_round_trip_and_world_positions(tmp_path):
    f = tmp_path / "m.kn5"
    m = np.eye(4)
    m[3, :3] = (10, 0, 5)
    kn5.write(f, [("dummy", "AC_TIME_0_L", list(m.flatten()), [("mesh", "1ROAD", [(0, 0, 0), (1, 0, 0), (0, 0, 1)], [(0, 1, 2)], 0)])], version=6)
    model = kn5.read(f)
    assert model.version == 6 and model.dummy("AC_TIME_0_L").position == (10.0, 0.0, 5.0)
    (mesh,) = model.meshes
    assert mesh.path == ("root", "AC_TIME_0_L")
    assert mesh.world_positions()[1].tolist() == [11.0, 0.0, 5.0]


def test_a_file_that_is_not_plain_is_refused_not_guessed(tmp_path):
    f = tmp_path / "x.kn5"
    f.write_bytes(b"sc6969" + struct.pack("<i", 5) + b"\xff" * 64)
    with pytest.raises(kn5.Unreadable):
        kn5.read(f)
    g = tmp_path / "y.kn5"
    g.write_bytes(b"\x00protected" * 20)
    assert not kn5.is_plain(g)


def test_ai_line_and_its_edges(tmp_path):
    f = tmp_path / "fast_lane.ai"
    ai.write(f, ring(), sides=5.0)
    line = ai.read(f)
    assert len(line.positions) == 400 and line.length == pytest.approx(2 * np.pi * 100, rel=0.01)
    left, right = line.edges()
    assert np.linalg.norm(left - right, axis=1).mean() == pytest.approx(10.0, rel=0.01)


def test_tracks_and_layouts_mods_included(install):
    layouts = track.all_layouts(install)
    ids = sorted(l.id for l in layouts)
    assert ids == ["mod_oval", "test_ring@full", "test_ring@short"]
    full = next(l for l in layouts if l.id == "test_ring@full")
    assert full.title == "Test Ring full" and full.length() == 628.0 and full.ui["pitboxes"] == "12"
    assert full.origin == "mod"


def test_a_layout_as_a_course(install, tmp_path):
    lay = track.find_layout(install, "test_ring", "short")
    written = track.write(lay, tmp_path / "out")
    glb_path, info_path = written
    assert glb_path.name == "test_ring__short.glb" and glb_path.read_bytes()[:4] == b"glTF"
    info = json.loads(info_path.read_text(encoding="utf-8"))
    assert info["layout"] == "short" and info["parts"]["ground:road"] > 0 and info["parts"]["ground:kerbs"] > 0
    assert info["parts"]["structure:barriers"] > 0 and info["parts"]["structure:objects"] > 0
    assert info["timing"][0]["index"] == 0 and info["timing"][1]["left"] == [100.0, 0.0, 92.0]
    assert info["grid"][0] == [-5.0, 0.0, 0.0] and len(info["pits"]) == 1
    assert len(info["racingLine"]["x"]) == 400 and "pitLane" in info and info["length"] == 628.0
    # Only the physical surfaces when asked for.
    info2 = track.build(lay, scenery=False, log=lambda *_: None).info
    assert "structure:objects" not in info2["parts"] and info2["parts"]["ground:road"] > 0


def test_cli_course_from_a_session_file_picks_the_driven_layout(install, tmp_path, capsys):
    pts = ring(60.0)
    session = {"format": "heat3d-session", "game": "assetto-corsa", "track": "test_ring", "laps": [
        {"format": "heat3d-lap", "channels": {"x": pts[:, 0].tolist(), "z": pts[:, 2].tolist()}}]}
    f = tmp_path / "s.session.json"
    f.write_text(json.dumps(session), encoding="utf-8")
    assert cli.main(["course", str(f), "--install", str(install), "-o", str(tmp_path / "c")]) == 0
    assert (tmp_path / "c" / "test_ring__short.glb").is_file()
    assert cli.main(["course", "nope", "--install", str(install)]) == 2


def test_the_car_file_has_each_car_in_its_own_shape(install, tmp_path):
    out = tmp_path / "ac.h3dcars"
    res = cars.build_pack(install, out, textures=False, log=lambda *_: None)
    assert res["cars"] == 1 and "other_coupe" in res["skipped"]
    assert out.read_bytes()[:8] == b"H3DCARS2"
    header, blobs = cars.read_pack(out)
    (car,) = header["cars"]
    assert header["version"] == 2 and header["game"] == "assetto-corsa" and car["key"] == "testa_roadster"
    assert car["make"] == "Testa" and car["model"] == "Roadster 2015" and car["year"] == 2015
    # True size: 4.1 m long, the roof at 1.25 m over the road (the wheels' bottoms).
    assert car["length"] == pytest.approx(4.1, abs=0.01) and car["height"] == pytest.approx(1.25, abs=0.01)
    fl, fr, rl, rr = car["wheels"]
    # Front ahead of rear, left on the left (x negative) whichever way the model's world is.
    assert fl[2] > rl[2] and fl[0] < 0 < fr[0] and fl[3] == pytest.approx(0.33, abs=0.01)
    # Both levels, finest first and whole (11 x 11 squares), the coarse one as the game has it, with its distance.
    fine, coarse = car["lods"]
    assert fine["distance"] == 15 and coarse["distance"] == 1000
    body = lambda lod: next(p for p in lod["parts"] if p["role"] == "body")
    assert sum(pc["faces"] for pc in body(fine)["pieces"]) == 11 * 11 * 2 + 8
    assert sum(pc["faces"] for pc in body(coarse)["pieces"]) == 5 * 5 * 2 + 8
    # Four wheels apart, about their hubs; the blurred rims are not drawn.
    wheels = sorted((p for p in fine["parts"] if p["role"] == "wheel"), key=lambda p: p["wheel"])
    assert [p["wheel"] for p in wheels] == [0, 1, 2, 3] and all(p["pieces"][0]["faces"] == 2 for p in wheels)
    assert wheels[0]["pivot"] == pytest.approx(fl[:3], abs=1e-3)
    # Materials: kinds from the names, the paint's colour from its texture, glass see-through.
    kinds = {m["name"]: m for m in car["materials"]}
    assert kinds["EXT_Carpaint"]["kind"] == "paint" and kinds["EXT_Carpaint"]["colour"] == [1.0, 0.0, 0.0]
    assert kinds["GLASS"]["kind"] == "glass" and kinds["GLASS"]["alpha"] < 1 and kinds["Tyre"]["kind"] == "tyre"
    # The buffers are where the header says, the faces within each piece and tiled by the groups.
    raw = blobs[0]
    assert len(raw) == car["rawBytes"]
    for lod in car["lods"]:
        for part in lod["parts"]:
            for pc in part["pieces"]:
                faces = np.frombuffer(raw, "<u2", pc["faces"] * 3, pc["faceAt"])
                assert faces.max() < pc["vertices"] and sum(n for _, n in pc["groups"]) == pc["faces"]
                normals = np.frombuffer(raw, "i1", pc["vertices"] * 3, pc["normalAt"]).reshape(-1, 3)
                assert np.all(np.abs(np.linalg.norm(normals, axis=1) - 127) < 3)


def test_a_part_over_the_16_bit_limit_is_cut_into_pieces():
    rng = np.random.default_rng(1)
    n = 150_000
    pos = rng.normal(size=(n, 3))
    tri = rng.integers(0, n, size=(120_000, 3))
    mat = rng.integers(0, 3, size=len(tri))
    pcs = cars.pieces(pos, None, tri, mat)
    assert len(pcs) >= 3 and all(len(p.positions) <= cars.MAX_PIECE for p in pcs)
    assert sum(len(p.faces) for p in pcs) == len(tri)
    # Every triangle survives with its corners and its material.
    back = np.concatenate([p.positions[p.faces].reshape(-1, 9) for p in pcs])
    want = pos[tri].reshape(-1, 9)
    assert {tuple(np.round(r, 6)) for r in back} == {tuple(np.round(r, 6)) for r in want}
    for p in pcs:
        mats = np.repeat([g[0] for g in p.groups], [g[1] for g in p.groups])
        assert np.all(np.diff(mats) >= 0)


def test_catalogue_cards(install, capsys):
    assert cli.main(["catalogue", "--json", "--install", str(install)]) == 0
    doc = json.loads(capsys.readouterr().out)
    card = next(c for c in doc["cars"] if c["id"] == "testa_roadster")
    assert card["powerBhp"] == 300 and card["weightKg"] == 1100 and card["drivetrain"] == "RWD" and card["class"] == "street"
    ring_track = next(t for t in doc["tracks"] if t["id"] == "test_ring")
    assert [l["layout"] for l in ring_track["layouts"]] == ["full", "short"]


def _replay(tmp_path, laps=2.5):
    n = int(laps * 2 * np.pi * 100 / 30 / 0.03)
    a = np.arange(n) * 0.03 * 30 / 100 - 0.05  # from just before the line, as from a grid
    mine = np.c_[100 * np.sin(a), np.zeros(n), 100 * (1 - np.cos(a))]
    other = np.c_[100 * np.sin(a - 0.2), np.zeros(n), 100 * (1 - np.cos(a - 0.2))]
    f = tmp_path / "AC_test_R"
    replay.write_test_replay(f, [("testa_roadster", "Me", mine), ("testa_roadster", "Them", other)], track="test_ring")
    return f


def test_replay_reads_every_car(tmp_path):
    rep = replay.read(_replay(tmp_path))
    assert rep.track == "test_ring" and rep.dt == pytest.approx(0.03) and len(rep.cars) == 2
    ch = replay.channels(rep.cars[0], rep.dt)
    assert np.median(ch["speed"]) == pytest.approx(30.0, rel=0.02)
    assert ch["gear"][0] == 3 and ch["throttle"][0] == 1.0 and ch["rpm"][0] == 6000
    # Heading from the axles: along the circle.
    assert ch["yaw"][0] == pytest.approx(np.pi / 2, abs=0.05)


def test_replay_session_cut_at_the_start_line(tmp_path):
    rep = replay.read(_replay(tmp_path))
    gate = ((0.0, 0.0, -8.0), (0.0, 0.0, 8.0))
    doc = replay.session(rep, gate=gate)
    assert doc["format"] == "heat3d-session" and doc["track"] == "test_ring"
    complete = [l for l in doc["laps"] if l["lap"]["complete"]]
    assert len(complete) == 2 and complete[0]["lap"]["seconds"] == pytest.approx(2 * np.pi * 100 / 30, abs=0.1)
    assert doc["others"][0]["car"]["name"] == "Them" and doc["others"][0]["car"]["id"] == "testa_roadster"
    # Without the track: one run per car.
    assert [l["lap"]["complete"] for l in replay.session(rep)["laps"]] == [False]


def test_convert_with_the_install_names_cars_and_cuts_laps(install, tmp_path, capsys):
    f = _replay(tmp_path)
    assert replay.is_replay(f)
    assert cli.main(["convert", str(f), "-o", str(tmp_path / "out"), "--install", str(install)]) == 0
    doc = json.loads((tmp_path / "out" / "AC_test_R.session.json").read_text(encoding="utf-8"))
    assert doc["car"]["name"] == "Testa Roadster 2015"
    assert sum(l["lap"]["complete"] for l in doc["laps"]) == 2


def test_a_replay_of_another_version_is_refused(tmp_path):
    f = tmp_path / "r"
    f.write_bytes(struct.pack("<i", 14) + b"\x00" * 64)
    with pytest.raises(replay.Unreadable):
        replay.read(f)


def test_pak_closing_record(tmp_path):
    f = tmp_path / "a.pak"
    tail = b"\x11" * 16 + b"\x01" + struct.pack("<Ii", 0x5A6F12E1, 8) + b"\x00" * 40
    f.write_bytes(b"\x00" * 1000 + tail)
    info = pak_info(f)
    assert info["pak"] and info["encryptedIndex"] and info["version"] == 8 and info["keyed"]


def test_car_origin_from_the_games_sound_list(tmp_path):
    from heat3d_ext_ac import cars

    install = make_install(tmp_path)
    sfx = install / "content" / "sfx"
    sfx.mkdir(parents=True, exist_ok=True)
    (sfx / "GUIDs.txt").write_text("{00000000-0000-0000-0000-000000000001} event:/cars/testa_roadster/engine_ext\n", encoding="utf-8")
    (install / "content" / "cars" / "dlc_not_owned").mkdir()
    by_id = {c.id: c for c in cars.all_cars(install)}
    assert by_id["testa_roadster"].card()["origin"] == "game"
    assert by_id["other_coupe"].card()["origin"] == "mod"
    result = cars.build_pack(install, tmp_path / "out.h3dcars", log=lambda *_: None)
    assert result["skipped"]["dlc_not_owned"] == "not installed (its folder is empty)"


def test_a_laps_time_is_from_where_the_line_was_crossed_not_from_the_frame_after(tmp_path):
    # Laps of 20.007 s and frames every 30 ms: told by the frames alone they were 20.01 or 19.98 s.
    t = np.arange(4 * 667) * 0.030
    a = 2 * np.pi * t / 20.007 + 1.0
    f = tmp_path / "laps.acreplay"
    replay.write_test_replay(f, [("testa_roadster", "Me", np.stack([60 * np.cos(a), 0 * a, 60 * np.sin(a)], 1))])
    doc = replay.session(replay.read(f), gate=((52.0, 0.0, 0.0), (68.0, 0.0, 0.0)))
    whole = [l["lap"]["seconds"] for l in doc["laps"] if l["lap"]["complete"]]
    assert len(whole) == 3 and whole == pytest.approx([20.007] * 3, abs=0.0015)


def test_a_lap_says_when_it_began_on_the_other_cars_clock(tmp_path):
    # Six seconds on the grid, 30 m before the line: too short a piece for a lap, but the others' clock ran through it.
    t = np.arange(3 * 667) * 0.030
    a = 2 * np.pi * np.maximum(0.0, t - 6.0) / 20.007 - 0.5
    f = tmp_path / "grid.acreplay"
    replay.write_test_replay(f, [("testa_roadster", "Me", np.stack([60 * np.cos(a), 0 * a, 60 * np.sin(a)], 1))])
    doc = replay.session(replay.read(f), gate=((52.0, 0.0, 0.0), (68.0, 0.0, 0.0)))
    first = doc["laps"][0]["lap"]
    assert first["complete"] and first["start"] == pytest.approx(6.0 + 20.007 * 0.5 / (2 * np.pi), abs=0.05)
