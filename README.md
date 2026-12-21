# 3DHeat Assetto Corsa: tracks, cars and replays for 3DHeat

**What is it?** This tool reads Assetto Corsa from your own install and gives
the [3DHeat](https://github.com/Holdi601/3DHeat) viewer what it needs to show
your driving on the real track:

- every **track layout** as a 3D course, drawn as the game draws it: the road,
  kerbs, grass, sand, barriers, buildings, stands, trees and fences with their
  textures, the **racing line**, the **pit lane**, the **start and finish
  line** and the **sector lines**, the grid and the pit boxes; the game's
  tracks and mod tracks alike;
- a **car file** with every car in its own shape at its true size, for the
  Race tab;
- the **catalogue**: each car's class, power, torque, weight and drivetrain,
  each track's layouts and lengths;
- your **replays** (`.acreplay`) as session files: every car of the replay,
  where it was and what it did, 33 times a second.

**Why would I use it?** To analyse your Assetto Corsa laps on the real track -
braking points, lines and corners in 3D, your car against the others.

**Example:** `heat3d-ac course my_session.json` -> `ks_nurburgring__layout_gp_a.glb`
and `ks_nurburgring__layout_gp_a.course.json`, in the game's own coordinates:
they drop into the viewer under the laps.

**Documentation:** [holdi601.github.io/3DHeat-Ext-AssettoCorsa](https://holdi601.github.io/3DHeat-Ext-AssettoCorsa/)
(English), with the [command reference](https://holdi601.github.io/3DHeat-Ext-AssettoCorsa/cli-reference.html).

Each game reader of 3DHeat is its own small project with its own licence file,
releases and issue tracker, so it can be installed, updated, maintained - or
withdrawn on a rights holder's request - on its own.

Everything it writes stays on your machine.

The window walks through four steps (find the game, choose, work, done) in the 3DHeat look, dark or light. On Windows the program opens only its window, with no console window; in a terminal it prints as usual, and `heat3d-assettocorsa-cli.cmd` in the same folder makes the terminal wait for it and pass on its exit code.

## In 3DHeat

Install it from the Games page of 3DHeat: 3DHeat installs it and runs it for you. The manifest
[`plugin.json`](plugin.json) in this repository, also beside the program in every release, tells 3DHeat
what the tool does, which games it is for and how to call it.

## Quick start

You need: Windows (or Linux with Steam), [Python](https://www.python.org/downloads/)
3.10 or later, and Assetto Corsa installed. No Git is needed.

1. Install the tool:

   ```bash
   python -m pip install https://github.com/Holdi601/3DHeat-Ext-AssettoCorsa/archive/refs/tags/v0.1.0.zip
   ```

2. Check that the game is found, and list its tracks (a game outside the Steam
   libraries needs `--install "<game folder>"`):

   ```bash
   heat3d-ac games
   heat3d-ac tracks
   ```

3. Record a session with [3DHeat GameCapture](https://github.com/Holdi601/3DHeat-GameCapture)
   (`python -m heat3d_capture telemetry --game ac -o laps`, drive, Ctrl+C), then
   export its track and the car file:

   ```bash
   heat3d-ac course laps\<date>_ac_session.json
   heat3d-ac cars -o assetto-corsa.h3dcars
   ```

4. In the [3DHeat viewer](https://github.com/Holdi601/3DHeat#quick-start):
   **Background / level -> 3D model...** and pick the `.glb`; the **Race
   analysis** tab, **Load lap files...** and pick the session file (and the
   `.h3dcars` file once, for the cars' shapes).

Replays instead of a recording: `heat3d-ac replays` lists the ones in your
Documents folder, `heat3d-ac convert <replay> -o sessions` turns each into a
session file (with the install found, the replay's laps are cut at the track's
start line and the cars are named as the game names them).

## Commands

| Command | Does |
|---|---|
| `games [--json]` | whether Assetto Corsa is installed, and its replay folder |
| `tracks [--json]` | every track and layout, the game's and mods', with name, length and origin |
| `course <lap or session file \| track[@layout]>` | one layout as a course: `<track>__<layout>.glb` and `.course.json`; from a lap file the layout is the one it names, or the one whose racing line the lap follows |
| `cars [-o file.h3dcars] [--only ID...] [--no-textures]` | every car's shape in its default skin, in one car file |
| `catalogue [--json] [-o file]` | the cars' cards and the tracks' layouts |
| `check-lap <lap or session file ...> [--track track@layout] [--set-height]` | how much of each complete lap has the track's road under it, and how high above it the car's centre is; `--set-height` gives laps recorded without a height (`meta.height: not recorded`) the road's height under them and writes it into the file |
| `replays [folder]` | the replays found |
| `convert <replay or folder> [-o out]` | replays into `heat3d-session` files, one per replay |

`course` options: `-o FOLDER` (default `$HEAT3D_LEVELS/assetto-corsa/courses`,
else here), `--no-scenery` (only the physical surfaces), `--no-textures` (flat
colours), `--detail-budget N` (a ceiling on the scenery's triangles). Every command takes `--install FOLDER`.

Exit status: 0 done; 1 reading or writing failed; 2 nothing found (no
install, no such track or replay; the message says which).

## The standalone program

Release builds (Windows, Linux) need no Python. Without arguments the program
opens a window; `heat3d-assettocorsa status --json` lists every track layout as
`new`, `changed`, `outdated` or `current` against what was exported before
(mod tracks installed later show up as `new`), and `extract --new` exports
those. The 3DHeat viewer's extractor manager drives it the same way.

## What comes out

**The course** (`.glb`, metres, Y up, the game's own world coordinates - the
same frame as the telemetry and the replays, so a lap lies on it without a
transform): every mesh the game draws, with its base-colour texture (JPEG, or
PNG with `alphaMode` MASK where the game cuts the surface out - trees, fences,
flags; BLEND for glass; at most 512 pixels across; a newer copy in the track's
`skins/default` wins). Layered ground (`ksMultilayer`) and detail maps
(`ksPerPixelMultiMap`) are baked into one image; a surface without a readable
texture is drawn in its colour (`COLOR_0`, with a white `baseColorFactor`). Parts: the physical
surfaces the game draws (`data/surfaces.ini` names them) as `ground:road`,
`ground:kerbs`, `ground:terrain`, `ground:sand`, `structure:barriers`; the other
painted ground as `ground:surface`; `structure:objects` and `structure:trees`;
the physics meshes the game does not draw as `nav:<surface>` (kept, not drawn).
The 3D grass blades and the far-away stand-ins are left out. With
`--no-scenery` only the physical surfaces are written, drawn; the racing line (`line:racing`) and the pit lane
(`line:pit`) as thin ribbons; the start and finish line
(`marker:start-finish`) and the sector lines (`marker:sector N`).

**The course's card** (`.course.json`, `heat3d-ac-track`): the track and
layout, the name, length, pit boxes and country from the track's own card,
the racing line with the speed, throttle and brake the game's AI plans along
it and the room either side of it, the pit lane, the timing lines
(`AC_TIME_n`), the grid (`AC_START_n`), the pit boxes (`AC_PIT_n`) and, for
point-to-point layouts, the start and finish gates.

**The car file** (`.h3dcars`): per car its folder name (the id the telemetry
and the replays name it by), make, model, year, length, height, its four
wheels and tail lamps, and the car as the game draws it: every level of detail
`lods.ini` names with the distance the game switches at, the finest (the car's
main `.kn5`) whole and unreduced. Each level is the body and the four wheels
apart (what hangs under the `WHEEL_LF`, `WHEEL_RF`, `WHEEL_LR`, `WHEEL_RR`
nodes: tyre, rim, disc; the blurred rims for speed, the cockpit's high-detail
copy for the driver's view and the broken glass shown only after a crash are
left out), with normals and each face's material: its kind (paint, glass, lamp,
tail lamp, tyre, rim, chrome, trim, interior, decal), from its name first, then
its shader and textures. Cars whose model is not a plain file keep their card
only and are listed as skipped. A car's physics file (`data.acd`) is not opened.

**Skins** (the default; `--no-textures` leaves them out): each car in its
default skin - `skins/default`, else the first skin folder by name - with the
skin's textures winning over the model's own. Per material its base colour
(the diffuse texture with the skin's detail texture where the diffuse is clear,
as the game's multimap shaders draw it: most cars' paint colour is the skin's
`metal_detail.dds`), its normal map turned to glTF's green-up convention (each
map's convention is read off the map: car models mix both), a roughness/metal
map from the shader's `txMaps` and specular values where they vary (else the
material's constant roughness and metal), and its alpha mode: glass blended,
grilles and logos cut out, sun strips and rim decals blended as decals. Images
are JPEG (PNG where alpha is used), base colour at most 1,024 pixels across
(256 for tyres, glass, lamps and small parts), normal and roughness maps at
most 512, about 4 MB a car at most, each image written once however many cars
share it. Each piece also carries its texture coordinates.

**The session file** from a replay (`heat3d-session`): the replay's first car
(the player's) as laps, every other car under `others` with its driver's name
as the replay gives it.

## ACC and AC EVO

They have tools of their own: [3DHeat ACC](https://github.com/Holdi601/3DHeat-Ext-ACC) and
[3DHeat AC EVO](https://github.com/Holdi601/3DHeat-Ext-ACEvo) (tracks, cars and catalogue); their
telemetry is recorded by GameCapture (`--game acc`, `--game acevo`).

## Terms

3DHeat Assetto Corsa is not affiliated with or endorsed by the makers or
publishers of Assetto Corsa. Assetto Corsa and related names and trademarks
belong to their owners. Nothing of the games is in this repository or
downloaded by it; what the tool makes comes out of your own install and stays
on your machine.

Rights holders: open an issue at
[github.com/Holdi601/3DHeat-Ext-AssettoCorsa/issues](https://github.com/Holdi601/3DHeat-Ext-AssettoCorsa/issues)
- we respond quickly and remove anything on request.

## Tests

```bash
python -m pip install -e .[test]
python -m pytest
```

On made-up data only: a small install, models, AI lines and replays built the
way the game lays them out.

## Licence

MIT ([`LICENSE`](LICENSE)). Third-party software it uses: [`LICENSES.md`](LICENSES.md).
