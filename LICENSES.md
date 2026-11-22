# Third-party licences

This tool is MIT licensed ([`LICENSE`](LICENSE)). What it uses, and under which
licence; each package's own source is what counts, not this file.

| Software | Licence | How it is used |
|---|---|---|
| numpy | BSD-3-Clause | a dependency, installed by pip: meshes, transforms, the replays' frames |
| pytest | MIT | development only: the tests |
| PyInstaller | GPL-2.0 with the bootloader exception | the release builds only: packs the standalone program; its exception allows any licence for the program it packs |

## The games' files

Assetto Corsa, Assetto Corsa Competizione and Assetto Corsa EVO belong to
their makers and publishers. This repository holds no file of the games and
nothing made from one; the tool reads the copy the user installed, on the
user's machine, and what it writes stays there. The model, AI-line and replay
readers were written for this tool from the files' own structure; no other
project's code was used.
