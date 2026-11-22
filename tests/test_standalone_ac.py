"""The standalone app on a made-up install: track layouts are its maps, new ones found, extracted and then current."""

from __future__ import annotations

import json

import pytest

from heat3d_ext_ac import standalone_spec
from heat3d_ext_ac.app import entry, update
from tests.fixtures import make_install, make_track


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "appdata"))
    monkeypatch.setenv("HEAT3D_LEVELS", str(tmp_path / "levels"))
    monkeypatch.setenv("HEAT3D_NO_UPDATE", "1")
    update.AUTO_THIS_RUN = False


def test_new_tracks_found_extracted_and_then_current(tmp_path, monkeypatch, capsys):
    install = make_install(tmp_path)
    monkeypatch.setenv("HEAT3D_AC", str(install))
    spec = standalone_spec.SPEC
    assert spec.has_maps()
    assert entry.main(spec, ["status", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    maps = {m["id"]: m["state"] for m in doc["games"][0]["maps"]}
    assert maps == {"mod_oval": "new", "test_ring@full": "new", "test_ring@short": "new"}
    assert entry.main(spec, ["extract", "--new", "--progress-json"]) == 0
    lines = [json.loads(l) for l in capsys.readouterr().out.splitlines() if l.startswith("{")]
    assert lines[-1] == {"event": "done", "ok": 3, "failed": 0}
    assert (tmp_path / "levels" / "assetto-corsa" / "courses" / "test_ring__full.glb").is_file()
    assert entry.main(spec, ["status", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert {m["state"] for m in doc["games"][0]["maps"]} == {"current"}
    # A mod track installed later is new; the others stay current.
    make_track(install, "new_mod_track", [""])
    assert entry.main(spec, ["status", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    states = {m["id"]: m["state"] for m in doc["games"][0]["maps"]}
    assert states["new_mod_track"] == "new" and states["mod_oval"] == "current"


def test_tasks_take_the_install(tmp_path, monkeypatch):
    install = make_install(tmp_path)
    monkeypatch.setattr(standalone_spec, "game_folders", lambda s, given=None: {"ac": install})
    tasks = {t.id: t for t in standalone_spec.SPEC.tasks}
    argv = tasks["cars"].argv({}, tmp_path / "levels")
    assert argv[:2] == ["heat3d-ac", "cars"] and argv[-2:] == ["--install", str(install)]
    for t in standalone_spec.SPEC.tasks:
        assert t.argv({i.key: "x" for i in t.inputs}, tmp_path)[0] in standalone_spec.SPEC.tools
