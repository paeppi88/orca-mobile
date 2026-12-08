"""Modelle aus Netzwerkspeicher laden (NAS über Home Assistant eingebunden).

HA bindet Netzwerkspeicher mit der Verwendung „Teilen“ unter /share/<Name> ein. Das Add-on sieht
/share nur lesend. Hier wird ausschließlich innerhalb dieses Ordners gelesen – keine Pfade nach außen,
auch nicht über symbolische Links.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(os.environ.get("NAS_ROOT", "/share"))
MODEL_EXT = (".stl", ".3mf", ".obj")
MAX_BYTES = 512 * 1024 * 1024  # Schutz vor Versehen (z. B. riesige Archive mit .3mf-Endung)
# Synology/Windows/macOS-Systemordner und versteckte Dateien ausblenden
HIDDEN = {"@eaDir", "#recycle", "#snapshot", "@Recycle", "$RECYCLE.BIN", "System Volume Information", "lost+found"}


class NasError(Exception):
    pass


def available() -> bool:
    return ROOT.is_dir()


def _resolve(rel: str) -> Path:
    """Relativen Pfad (aus der App) sicher auflösen – muss innerhalb von ROOT bleiben."""
    rel = (rel or "").replace("\\", "/").strip("/")
    root = ROOT.resolve()
    p = (root / rel).resolve()
    if p != root and root not in p.parents:
        raise NasError("Pfad liegt außerhalb des Netzwerkspeichers")
    return p


def _visible(name: str) -> bool:
    return not name.startswith(".") and name not in HIDDEN


def list_dir(rel: str = "") -> dict:
    if not available():
        raise NasError("Kein Netzwerkspeicher verfügbar")
    p = _resolve(rel)
    if not p.is_dir():
        raise NasError("Ordner nicht gefunden")
    dirs, files = [], []
    try:
        entries = list(os.scandir(p))
    except PermissionError as ex:
        raise NasError("Keine Leserechte für diesen Ordner") from ex
    root = ROOT.resolve()
    for e in entries:
        if not _visible(e.name):
            continue
        try:
            if e.is_symlink():  # Links nur zeigen, wenn sie innerhalb des Netzwerkspeichers bleiben
                t = Path(e.path).resolve()
                if t != root and root not in t.parents:
                    continue
            if e.is_dir():
                dirs.append({"name": e.name})
            elif e.is_file() and e.name.lower().endswith(MODEL_EXT):
                st = e.stat()
                files.append({"name": e.name, "size": st.st_size, "mtime": int(st.st_mtime)})
        except OSError:
            continue  # z. B. kaputter Link oder Netzwerkfehler bei einem Eintrag
    key = lambda x: x["name"].casefold()  # noqa: E731
    return {"path": "" if p == root else p.relative_to(root).as_posix(),
            "dirs": sorted(dirs, key=key), "files": sorted(files, key=key)}


def read_model(rel: str) -> tuple[bytes, str]:
    if not available():
        raise NasError("Kein Netzwerkspeicher verfügbar")
    p = _resolve(rel)
    if not p.is_file():
        raise NasError("Datei nicht gefunden")
    if not p.name.lower().endswith(MODEL_EXT):
        raise NasError("Nur STL, 3MF und OBJ können geladen werden")
    if p.stat().st_size > MAX_BYTES:
        raise NasError(f"Datei ist zu groß (über {MAX_BYTES // 1024 // 1024} MB)")
    try:
        return p.read_bytes(), p.name
    except PermissionError as ex:
        raise NasError("Keine Leserechte für diese Datei") from ex
