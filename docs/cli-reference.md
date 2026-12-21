---
title: Command reference
nav_order: 2
---

# Command reference

Every command and option as `heat3d-ac` prints them (`heat3d-ac <command> --help`).

```text
usage: heat3d-ac [-h] [--version]
                 {games,tracks,course,cars,catalogue,check-lap,replays,convert} ...

Assetto Corsa tracks, cars and replays from your own install, for 3DHeat.

positional arguments:
  {games,tracks,course,cars,catalogue,check-lap,replays,convert}
    games               whether Assetto Corsa is installed, and its replay
                        folder
    tracks              every track and layout in the install, the game's and
                        mods'
    course              a track layout as a 3DHeat course
    cars                every car in its own shape and size, as a car file for
                        the Race tab
    catalogue           the cars' cards and the tracks' layouts
    check-lap           how much of each complete lap lies on the track's road
    replays             the Assetto Corsa replays in your Documents folder
    convert             replays into heat3d-session files (one per replay)

options:
  -h, --help            show this help message and exit
  --version             show program's version number and exit
```

## games

```text
usage: heat3d-ac games [-h] [--install INSTALL] [--json]

options:
  -h, --help         show this help message and exit
  --install INSTALL  the game's folder, when it is in no Steam library
  --json
```

## tracks

```text
usage: heat3d-ac tracks [-h] [--install INSTALL] [--json]

options:
  -h, --help         show this help message and exit
  --install INSTALL  the game's folder, when it is in no Steam library
  --json
```

## course

```text
usage: heat3d-ac course [-h] [-o OUT] [--install INSTALL] [--no-scenery]
                        [--no-textures] [--detail-budget DETAIL_BUDGET]
                        target

positional arguments:
  target                a lap or session file (its track and layout), or a
                        track id, with @layout for one layout

options:
  -h, --help            show this help message and exit
  -o, --out OUT         the folder to write into (default:
                        $HEAT3D_LEVELS/assetto-corsa/courses, else here)
  --install INSTALL     the game's folder, when it is in no Steam library
  --no-scenery          only the physical surfaces (road, kerbs, grass,
                        walls), not everything else the game draws
  --no-textures         flat colours, no textures (a smaller file)
  --detail-budget DETAIL_BUDGET
                        a ceiling on the scenery's triangles (default
                        4,000,000)
```

## cars

```text
usage: heat3d-ac cars [-h] [-o OUT] [--only [ONLY ...]] [--no-textures]
                      [--install INSTALL]

options:
  -h, --help         show this help message and exit
  -o, --out OUT      the .h3dcars file (default: $HEAT3D_LEVELS/assetto-
                     corsa/assetto-corsa.h3dcars)
  --only [ONLY ...]  only these car ids
  --no-textures      shapes and flat colours only, no skins (a smaller file,
                     version 2 as before 0.6.0)
  --install INSTALL  the game's folder, when it is in no Steam library
```

## catalogue

```text
usage: heat3d-ac catalogue [-h] [--json] [-o OUT] [--install INSTALL]

options:
  -h, --help         show this help message and exit
  --json
  -o, --out OUT      write the catalogue to this JSON file
  --install INSTALL  the game's folder, when it is in no Steam library
```

## check-lap

```text
usage: heat3d-ac check-lap [-h] [--track TRACK] [--least LEAST] [--set-height]
                           [--install INSTALL]
                           files [files ...]

positional arguments:
  files              lap or session files

options:
  -h, --help         show this help message and exit
  --track TRACK      the track, with @layout, where the file does not name it
                     as the game does
  --least LEAST      percent below which the exit status is 1 (default 98)
  --set-height       laps recorded without a height get the road's under them,
                     written back into the file
  --install INSTALL  the game's folder, when it is in no Steam library
```

## replays

```text
usage: heat3d-ac replays [-h] [folder]

positional arguments:
  folder

options:
  -h, --help  show this help message and exit
```

## convert

```text
usage: heat3d-ac convert [-h] [-o OUT] [--install INSTALL] replay

positional arguments:
  replay             a replay, or a folder of them

options:
  -h, --help         show this help message and exit
  -o, --out OUT      a folder, or a .json file for one replay
  --install INSTALL  the game's folder, when it is in no Steam library
```

The standalone program takes the same as the 3DHeat Library runs every replay reader:
`heat3d-assettocorsa convert <replay>... -o <out> [--progress-json]` (each replay in turn, one JSON
line per step with `--progress-json`) and `heat3d-assettocorsa info <replay> --json` (what the file
says without converting it).
