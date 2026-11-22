"""
What the other two games' files allow, checked on the user's own install and
never more than checked: Assetto Corsa Competizione keeps its tracks and cars
in Unreal Engine `.pak` archives, Assetto Corsa EVO in its own containers.

For a `.pak` the archive's closing record says whether its index is encrypted
(a flag and the id of the key it needs); that record is read, nothing else.
An encrypted archive is reported as such and left alone.
"""

from __future__ import annotations

import struct
from collections import Counter
from pathlib import Path

PAK_MAGIC = 0x5A6F12E1


def pak_info(path: Path) -> dict:
    """A `.pak`'s version and whether its index is encrypted, from its closing record."""
    size = path.stat().st_size
    with open(path, "rb") as f:
        f.seek(max(0, size - 512))
        tail = f.read()
    at = tail.rfind(struct.pack("<I", PAK_MAGIC))
    if at < 17:
        return {"file": path.name, "bytes": size, "pak": False}
    version = struct.unpack_from("<i", tail, at + 4)[0]
    encrypted_index = bool(tail[at - 1])
    key = tail[at - 17 : at - 1]
    return {"file": path.name, "bytes": size, "pak": True, "version": version, "encryptedIndex": encrypted_index,
            "keyed": any(key)}


def inspect(game: str, install: Path) -> dict:
    """What an ACC or AC EVO install holds, and what of it is plain."""
    if game == "acc":
        paks = sorted(install.rglob("*.pak"))
        info = [pak_info(p) for p in paks]
        enc = [i for i in info if i.get("encryptedIndex")]
        return {
            "game": game,
            "install": str(install),
            "paks": info,
            "summary": (f"{len(paks)} archives, {len(enc)} with an encrypted index"
                        + ("; those stay closed: their tracks and cars are not read" if enc else
                           "; none is encrypted, so a reader for them is possible (not written yet)")),
        }
    kinds = Counter(p.suffix.lower() or "(none)" for p in install.rglob("*") if p.is_file())
    return {
        "game": game,
        "install": str(install),
        "fileTypes": dict(kinds.most_common(20)),
        "summary": "the files by type; no reader for this game's containers yet",
    }
