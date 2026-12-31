# Changelog


## 0.6.5

- **Lap times out of a replay are exact.** They were told in steps of 30 thousandths of a second, so two close laps could
  change places. Convert your replays again to get this.
- **The car ahead is found from the start of a race on.** The time on the grid was left out, so the other cars were
  looked for in the wrong place. Convert your replays again to get this too.

## 0.6.4

- **Grass and ground have their real colours.** On many tracks they were white or too dark. Extract your courses
  again to get this.
- **Courses stay smooth from far away and exact close up.** You see the same course, only drawn faster.
- **Looking for new courses no longer slows the PC down.** Big game files are read again only when the game was
  updated.
- **Coming from 0.6.2 or older:** updating inside the old program does not work on Windows. Close it, click the file
  that ends in `windows-x64.zip` under **Assets** on this page, unpack it into a new folder and start it from there.
  Your settings stay. You do this only once: after that, updates install themselves. If you use the 3DHeat app, it
  updates its tools for you.

### Details

- Detail steps for courses: after a course is written its structures are cut into cells, each a placed kind whose
  finest shape is the course exactly as before and whose coarser shapes (about 1/4, 1/16, 1/64 of the triangles)
  are drawn with distance (3DHeat-GameFiles 1.7.0 `lod-steps`, now a dependency). 3DHeat's Level detail has real
  steps: Full is the course as before, triangle for triangle. `--no-lod-steps` keeps one mesh. Courses written
  before keep working (not outdated); `python -m heat3d_gamefiles lod-steps <course.glb>` gives them steps.
- A check for new maps reads a game's item lists and hashes its big archives again only when the game or the tool changed,
  and no longer holds the PC up while it runs.
- Everything since 0.6.2 is in this version too; the changes of 0.6.3 are listed in `CHANGELOG.md`.

## 0.6.5

- An extract that writes an empty or broken .glb (or any other empty file) is no longer recorded as
  installed: the map fails with "<file>: empty or broken glTF, not installed", and the status shows such a
  file already in the levels folder as `changed`, so the program offers to extract it again.

## 0.6.3

- Layered ground (`ksMultilayer`) no longer shows its bare white tint: its 16-bit mask (A4R4G4B4) is read by its bit
  masks, and textures are shrunk channel by channel (Pillow weighted the colour by alpha, which turned a mask whose
  alpha is 0 black, and darkened every texel with little alpha). On the test level the grass went from white to
  its green-brown layers. Courses made before 0.6.3 count as outdated.

## 0.6.2

- `check-lap --set-height`: laps recorded without a height (`meta.height: not recorded`, such as the agents' laps of the
  AssettoCorsaGym dataset) get the height of the road under them, written into the file, so they lie on the course in 3D.

## 0.6.1

- The road of tracks whose `surfaces.ini` names it with a dash or a digit (`TRM-BRC` at Barcelona, `MONZA-ASPH`,
  `ASPH-NURB`, `ASPH-SPA_BLACK`, `3DIMP` ...) is written as road. Such surfaces were drawn, but as unnamed ground.
- `check-lap`: how much of a lap has the track's road under it, for laps from any source.

## 0.6.0

- Layered ground whose detail layer is stretched across many images (a multiplier below 1, e.g. 0.0015) no longer
  fails with MemoryError: only the part of the detail that shows is stretched to the image.
- Cars look as the game draws them (car file version 3, `H3DCARS3`): each car in its default skin
  (`skins/default`, else the first skin folder by name; the skin's textures win over the model's). Per material
  its base colour with the skin's detail texture baked in where the diffuse is clear (most cars' paint colour
  is the skin's `metal_detail.dds`), its normal map in glTF's green-up convention (read off each map, as car
  models mix both), a roughness/metal map from `txMaps` and the specular values where they vary, else constant
  `roughness`/`metallic`, and its alpha mode (glass BLEND, grilles and logos MASK, sun strips and rim decals
  BLEND as kind `decal`). Each piece carries its texture coordinates (`uvAt`); images (JPEG, PNG where alpha is
  used; base <= 1,024 px, maps <= 512, tyres/glass/small parts <= 256, about 4 MB a car) are written once each
  at the file offsets the header gives. `cars --no-textures` writes version 2 as before.
- Material kinds come from the material's name first (`EXT_Carpaint` is paint, not chrome after its
  `metal_detail` texture); broken-glass meshes (shown only after a crash) are left out.
- `cars.write_file` writes either version for other tools (the ACC tool's stand-in cars).

## 0.5.0

- Courses look as the game draws them (course format 2): every visible mesh with its base-colour texture,
  not only the physical surfaces in flat colours. Textures from the track model (DDS, PNG, JPEG; a newer copy
  in `skins/default` wins), at most 512 pixels across, JPEG; PNG with `alphaMode` MASK where the game cuts the
  surface out (alpha-tested shaders: trees, fences, flags, see-through decals), BLEND for glass. Layered ground
  (`ksMultilayer`: diffuse x detail layers by mask) and detail maps (`ksPerPixelMultiMap`) are baked into one
  image; ground the game leaves black under its 3D grass takes the grass colour. A surface without a readable
  texture is drawn in its colour as `COLOR_0` (with a white `baseColorFactor`, so the two do not multiply).
- The physics meshes the game does not draw are `nav:<surface>` parts (picked, not drawn), so they no longer
  cover the painted road. 3D grass blades (`ksGrass`) and far-away stand-ins (`lod in` > 0) are left out.
- `course`: scenery is the default (`--no-scenery` for the old output), `--no-textures` for flat colours.
  The app treats courses made before 0.5.0 as outdated. Needs Pillow.

## 0.4.2

- Assetto Corsa only: ACC and AC EVO have tools of their own now
  ([3DHeat ACC](https://github.com/Holdi601/3DHeat-Ext-ACC), [3DHeat AC EVO](https://github.com/Holdi601/3DHeat-Ext-ACEvo)).
  `games` lists Assetto Corsa and its replays only, the `paks` command is gone (`heat3d-acc paks` has it), and
  `plugin.json` no longer claims ACC's and AC EVO's installs and programs. The functions the ACC tool reads this
  tool for (`install.find`, `others.pak_info`) stay.

## 0.4.1

- First run on a real install (180 cars, 21 tracks, 45 layouts): everything exports.
- The catalogue calls a car the game's when the game's own sound list (`content/sfx/GUIDs.txt`) names it: the
  older Kunos cars without `ks_` in their folder name (the Abarth 500, for one) were called mods.
- A car whose folder is empty (a DLC not installed) is skipped as "not installed", not as "no model file".

## 0.4.0

- The car file carries each car as the game draws it (car file version 2): every level of detail `lods.ini`
  names, the finest whole and unreduced (it was the coarsest, cut down to 30,000 faces), each with the distance
  the game switches at; the body and the four wheels apart, so the viewer turns and rolls them; normals; each
  face's material, with its kind and the colour of its diffuse texture; tail lamps from their material. A part
  over 65,000 vertices is cut into pieces. Each car's data is its own gzip member, read by the viewer when a lap
  is drawn as that car. Needs a 3DHeat from this release on.

## 0.3.0

- `plugin.json`: the manifest 3DHeat's Games page reads to know what this tool does, which games it is
  for and how to call it. The release archive carries it and the tool's icon (`icon-64.png`) beside the
  program.
- The shared app (3DHeat extractor kit) with new-content detection: `status --json` reports content
  entries and the install's new items beside the maps, and `check-new [--json] [--auto-extract]` is the
  unattended check that skips the game while it runs or updates and extracts only what is new (never
  replaces files).
- Outputs made before the extract record (`.heat3d-extract.json`) existed are no longer all called
  outdated: when every output is newer than the game files it was made from it counts as current
  (`"untracked": true` in `status --json`), otherwise outdated.
- Matches converted by 0.2.0 stay current (`currentFrom` in `plugin.json`): this release does not
  change the converted output, so 3DHeat does not convert them again.

## 0.2.0

- Its own icon: the 3DHeat cube with an "AC" text badge (letters in 3DHeat's colours), as the program,
  window, taskbar and docs icon.
- A new window: the 3DHeat look in dark and light (follows the system, switchable), the logo and icon,
  sharp at any display scaling. Four steps that fill the window: find the game (each requirement with its
  fix), choose (track layouts ticked when there is something to do, filters, search; the car file,
  catalogue and replays with their fields inline), work (progress, time left, cancel), done (open in
  3DHeat, open the output folder, and for a failure what went wrong and what to do).
- No console window on Windows: the program is a window program. From a terminal it still prints as
  before; `heat3d-assettocorsa-cli.cmd` beside it waits for it in a terminal and passes its exit code.
- `heat3d-assettocorsa convert <replay>... -o <out> [--progress-json]` and `info <replay> --json`, as the
  3DHeat Library runs every replay reader.
- The update offer in the same look: Update now / Later / Skip this version.
- CI draws every page and dialog of the window and checks the Windows build is a window program.

## 0.1.0

- Track layouts (the game's and mods') as courses: physical surfaces, racing line, pit lane, start/finish and sector
  lines, grid and pit boxes, in the game's own coordinates; `course` finds the layout from a lap or session file.
- A car file with every car's shape at its true size, from its least detailed plain model; the catalogue of cars
  and tracks from their cards.
- Replays (`.acreplay`, version 16) as `heat3d-session` files with every car.
- The standalone program: track layouts as maps, new, changed and outdated ones found by the manifest.
- ACC and AC EVO: what their archives allow, reported.
