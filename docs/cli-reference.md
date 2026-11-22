---
title: Command reference
nav_order: 2
---

# Command reference

Every command and option as `heat3d-ac` prints them (`heat3d-ac <command> --help`).

```text
usage: heat3d-ac [-h] [--version]
                 {games,tracks,course,cars,catalogue,replays,convert,paks} ...

Assetto Corsa tracks, cars and replays from your own install, for 3DHeat.

positional arguments:
  {games,tracks,course,cars,catalogue,replays,convert,paks}
    games               which of the three games are installed
    tracks              every track and layout in the install, the game's and
                        mods'
    course              a track layout as a 3DHeat course
    cars                every car in its own shape and size, as a car file for
                        the Race tab
    catalogue           the cars' cards and the tracks' layouts
    replays             the Assetto Corsa replays in your Documents folder
    convert             replays into heat3d-session files (one per replay)
    paks                ACC / AC EVO: what their archives allow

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
usage: heat3d-ac course [-h] [-o OUT] [--install INSTALL] [--scenery]
                        [--detail-budget DETAIL_BUDGET]
                        target

positional arguments:
  target                a lap or session file (its track and layout), or a
                        track id, with @layout for one layout

options:
  -h, --help            show this help message and exit
  -o, --out OUT         the folder to write into (default:
                        $HEAT3D_LEVELS/assetto-corsa/courses, else here)
  --install INSTALL     the game's folder, when it is in no Steam library
  --scenery             also the track's other visible models (buildings,
                        stands, trees)
  --detail-budget DETAIL_BUDGET
                        a ceiling on the scenery's triangles (default
                        4,000,000)
```

## cars

```text
usage: heat3d-ac cars [-h] [-o OUT] [--only [ONLY ...]] [--install INSTALL]

options:
  -h, --help         show this help message and exit
  -o, --out OUT      the .h3dcars file (default: $HEAT3D_LEVELS/assetto-
                     corsa/assetto-corsa.h3dcars)
  --only [ONLY ...]  only these car ids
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

## paks

```text
usage: heat3d-ac paks [-h] [--game {acc,acevo}] [--json] [--install INSTALL]

options:
  -h, --help          show this help message and exit
  --game {acc,acevo}
  --json
  --install INSTALL   the game's folder, when it is in no Steam library
```
