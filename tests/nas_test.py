#!/usr/bin/env python3
"""NAS-Import (📁 Vom NAS): Ordner anzeigen, nur Modelle, nichts außerhalb von /share lesbar.

Läuft ohne Orca und ohne Netz: python3 tests/nas_test.py
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon/orca_server_beta"))

STL = b"""solid t
facet normal 0 0 1
 outer loop
  vertex 0 0 0
  vertex 10 0 0
  vertex 0 10 0
 endloop
endfacet
facet normal 0 0 1
 outer loop
  vertex 0 0 0
  vertex 0 10 0
  vertex 0 0 10
 endloop
endfacet
endsolid t
"""

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    share, outside = tmp / "share", tmp / "geheim"
    (share / "nas3d" / "Halter").mkdir(parents=True)
    (share / "nas3d" / "@eaDir").mkdir()          # Synology-Systemordner
    (share / "nas3d" / "#recycle").mkdir()
    (share / "nas3d" / "Halter" / "Haken.stl").write_bytes(STL)
    (share / "nas3d" / "Box.3MF").write_bytes(b"x")  # Groß-/Kleinschreibung egal
    (share / "nas3d" / "notiz.txt").write_text("nein")
    (share / "nas3d" / ".versteckt.stl").write_bytes(STL)
    outside.mkdir()
    (outside / "passwort.stl").write_bytes(STL)
    os.symlink(outside, share / "nas3d" / "Link nach außen")
    os.symlink(outside / "passwort.stl", share / "nas3d" / "link.stl")
    os.symlink(share / "nas3d" / "Halter", share / "nas3d" / "Verknüpfung Halter")  # Link innerhalb: erlaubt

    os.environ["NAS_ROOT"] = str(share)
    from app import nas  # noqa: E402
    from app import meshes  # noqa: E402

    top = nas.list_dir("")
    assert top["path"] == "" and [d["name"] for d in top["dirs"]] == ["nas3d"] and not top["files"], top

    d = nas.list_dir("nas3d")
    names_d = [x["name"] for x in d["dirs"]]
    names_f = [x["name"] for x in d["files"]]
    print("Ordner:", names_d, " Dateien:", names_f)
    assert "Halter" in names_d and "@eaDir" not in names_d and "#recycle" not in names_d, names_d
    assert "Link nach außen" not in names_d and "link.stl" not in names_f, (names_d, names_f)
    assert "Box.3MF" in names_f and "notiz.txt" not in names_f and ".versteckt.stl" not in names_f, names_f

    assert "Verknüpfung Halter" in names_d, names_d
    sub = nas.list_dir("nas3d/Halter/")
    assert sub["path"] == "nas3d/Halter" and [f["name"] for f in sub["files"]] == ["Haken.stl"], sub

    data, name = nas.read_model("nas3d/Halter/Haken.stl")
    m = meshes.load_any(data, name)
    assert name == "Haken.stl" and len(m) == 1 and len(m[0].faces) == 2, m

    # nichts außerhalb von /share – weder mit ../ noch über Links noch mit absoluten Pfaden
    for bad in ("../geheim/passwort.stl", "nas3d/../../geheim/passwort.stl", "nas3d/Link nach außen/passwort.stl",
                "nas3d/link.stl", str(outside / "passwort.stl"), "nas3d/notiz.txt", "nas3d/fehlt.stl"):
        try:
            nas.read_model(bad)
        except nas.NasError as ex:
            print(f"abgelehnt: {bad!r} – {ex}")
        else:
            raise AssertionError(f"hätte abgelehnt werden müssen: {bad}")
    for bad in ("..", "nas3d/Link nach außen", str(outside)):
        try:
            nas.list_dir(bad)
        except nas.NasError:
            pass
        else:
            raise AssertionError(f"Ordner hätte abgelehnt werden müssen: {bad}")

    # Ohne eingebundenen Speicher: sauber „nicht verfügbar“
    nas.ROOT = tmp / "gibtsnicht"
    assert not nas.available()

print("OK – NAS-Import liest nur Modelle innerhalb von /share")
