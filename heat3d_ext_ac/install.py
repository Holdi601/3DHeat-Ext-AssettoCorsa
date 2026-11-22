"""
Where the games are on this machine: the Steam libraries' folders, or a folder
the user names; and the user's own replays.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

#: The folder each game installs into under a Steam library's steamapps/common.
FOLDERS = {
    "ac": ("assettocorsa",),
    "acc": ("Assetto Corsa Competizione",),
    "acevo": ("Assetto Corsa EVO", "Assetto Corsa Evo"),
}
NAMES = {"ac": "Assetto Corsa", "acc": "Assetto Corsa Competizione", "acevo": "Assetto Corsa EVO"}
#: What marks a folder as the game's install.
MARKERS = {
    "ac": ("content/tracks", "content/cars"),
    "acc": ("AC2", "acc.exe", "AC2/Content"),
    "acevo": ("content", "AssettoCorsaEVO.exe", "acevo.exe"),
}


def steam_roots() -> list[Path]:
    roots: list[Path] = []
    if sys.platform == "win32":
        try:
            import winreg

            for hive, key in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),):
                with winreg.OpenKey(hive, key) as k:
                    roots.append(Path(winreg.QueryValueEx(k, "SteamPath")[0]))
        except OSError:
            pass
        for env in ("ProgramFiles(x86)", "ProgramFiles"):
            if os.environ.get(env):
                roots.append(Path(os.environ[env]) / "Steam")
    else:
        home = Path.home()
        roots += [home / ".steam" / "steam", home / ".local" / "share" / "Steam",
                  home / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam"]
    seen, out = set(), []
    for r in roots:
        key = str(r).lower()
        if key not in seen and r.is_dir():
            seen.add(key)
            out.append(r)
    return out


def steam_libraries() -> list[Path]:
    """Every Steam library's steamapps/common folder."""
    libs: list[Path] = []
    for root in steam_roots():
        libs.append(root / "steamapps" / "common")
        vdf = root / "steamapps" / "libraryfolders.vdf"
        try:
            text = vdf.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for m in re.finditer(r'"path"\s+"([^"]+)"', text):
            libs.append(Path(m.group(1).replace("\\\\", "\\")) / "steamapps" / "common")
    seen, out = set(), []
    for lib in libs:
        key = str(lib).lower()
        if key not in seen and lib.is_dir():
            seen.add(key)
            out.append(lib)
    return out


def is_install(game: str, folder: Path) -> bool:
    return folder.is_dir() and any((folder / m).exists() for m in MARKERS[game])


def find(game: str, given: str | Path | None = None) -> Path | None:
    """The game's folder: the one given (or a folder inside it), else the first Steam library that has it."""
    if given:
        p = Path(given)
        for candidate in (p, *p.parents):
            if is_install(game, candidate):
                return candidate
        return None
    env = os.environ.get(f"HEAT3D_{game.upper()}")
    if env and is_install(game, Path(env)):
        return Path(env)
    for lib in steam_libraries():
        for name in FOLDERS[game]:
            p = lib / name
            if is_install(game, p):
                return p
    return None


def documents() -> list[Path]:
    """The user's Documents folders (where the games keep replays)."""
    out = []
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            # CSIDL_PERSONAL: the Documents folder, wherever the user moved it.
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:
                out.append(Path(buf.value))
        except Exception:
            pass
    out.append(Path.home() / "Documents")
    seen, res = set(), []
    for p in out:
        if str(p).lower() not in seen and p.is_dir():
            seen.add(str(p).lower())
            res.append(p)
    return res


def replay_folders(game: str = "ac") -> list[Path]:
    sub = {"ac": ("Assetto Corsa", "replay"), "acc": ("Assetto Corsa Competizione", "Replay")}[game]
    out = []
    for d in documents():
        p = d.joinpath(*sub)
        if p.is_dir():
            out.append(p)
    return out


def read_json(path: Path) -> dict:
    """A `ui_*.json` as the game's own reader takes it: a byte-order mark, comments, stray commas and control characters allowed."""
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    text = re.sub(r"(?m)^\s*//.*$", "", text)
    text = re.sub(r",(\s*[}\]])", r"\1", text)
    text = "".join(c if c >= " " or c in "\t" else " " for c in text)
    try:
        doc = json.loads(text, strict=False)
    except ValueError:
        return {}
    return doc if isinstance(doc, dict) else {}


def read_ini(path: Path) -> dict[str, dict[str, str]]:
    """An `.ini` of the game's: sections of KEY=VALUE, `;` and `//` comments."""
    out: dict[str, dict[str, str]] = {}
    section = ""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        line = re.split(r";|//", line, maxsplit=1)[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            out.setdefault(section, {})
        elif "=" in line:
            k, v = line.split("=", 1)
            out.setdefault(section, {})[k.strip().upper()] = v.strip()
    return out
