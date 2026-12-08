#!/usr/bin/env python3
"""Filament-/Prozessprofile nur beim passenden Drucker anzeigen (wie OrcaSlicer, Reiter „Abhängigkeiten“).

Nachgestellte Profile: zwei Drucker, die beide vom selben Grundprofil (fdm_machine_common) erben,
dazu eigene Drucker und eigene Filament-/Prozessprofile mit und ohne compatible_printers.
Läuft ohne Orca und ohne Netz: python3 tests/profile_compat_test.py
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon/orca_server_beta"))
from app.profile_io import import_profiles  # noqa: E402
from app.profiles import ProfileStore  # noqa: E402

A = "Test A 0.4 nozzle"
B = "Test B 0.4 nozzle"


def write(p: Path, d: dict):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d), encoding="utf-8")


def build(tmp: Path) -> ProfileStore:
    sysd, user = tmp / "system", tmp / "user"
    machines = [
        {"name": "fdm_machine_common", "instantiation": "false"},
        {"name": "Test common", "inherits": "fdm_machine_common", "instantiation": "false"},
        {"name": A, "inherits": "Test common", "instantiation": "true"},
        {"name": B, "inherits": "Test common", "instantiation": "true"},
    ]
    filaments = [
        {"name": "fdm_filament_common", "instantiation": "false"},
        {"name": "Test PLA @A", "inherits": "fdm_filament_common", "instantiation": "true", "compatible_printers": [A]},
        {"name": "Test PLA @B", "inherits": "fdm_filament_common", "instantiation": "true", "compatible_printers": [B]},
    ]
    processes = [
        {"name": "fdm_process_common", "instantiation": "false"},
        {"name": "0.20mm Test @A", "inherits": "fdm_process_common", "instantiation": "true", "compatible_printers": [A]},
    ]
    vendor = {"name": "Test", "machine_model_list": [{"name": "Test A"}],
              "machine_list": [], "filament_list": [], "process_list": []}
    for key, folder, items in (("machine_list", "machine", machines), ("filament_list", "filament", filaments),
                               ("process_list", "process", processes)):
        for d in items:
            sub = f"{folder}/{d['name']}.json"
            write(sysd / "Test" / sub, d)
            vendor[key].append({"name": d["name"], "sub_path": sub})
    write(sysd / "Test.json", vendor)
    store = ProfileStore(sysd, user, ["Test"])
    # Eigene Drucker: „Mein A“ erbt von A, „Mein A Kopie“ von „Mein A“, „Mein B“ von B
    store.save_user("machine", "Mein A", A, {})
    store.save_user("machine", "Mein A Kopie", "Mein A", {})
    store.save_user("machine", "Mein B", B, {})
    return store


def names(store, t, machine):
    return {p["name"] for p in store.list(t, machine) if not p["system"]}


with tempfile.TemporaryDirectory() as tmp:
    store = build(Path(tmp))

    # 1) Import wie aus der Orca-Cloud/vom PC: compatible_printers mit mehreren Druckern,
    #    nur der erste landet als _machine – entscheidend muss die ganze Liste sein.
    import_profiles(store, [
        ("filament", {"name": "PLA nur Mein A", "inherits": "Test PLA @A", "from": "User",
                      "compatible_printers": ["Mein A"]}, "f1.json"),
        ("filament", {"name": "PLA nur Mein B", "inherits": "Test PLA @B", "from": "User",
                      "compatible_printers": ["Mein B"]}, "f2.json"),
        ("filament", {"name": "PLA A und B", "inherits": "fdm_filament_common", "from": "User",
                      "compatible_printers": ["Mein A", B]}, "f3.json"),
        ("filament", {"name": "PLA für alle", "inherits": "fdm_filament_common", "from": "User"}, "f4.json"),
        ("process", {"name": "Prozess nur Mein B", "inherits": "0.20mm Test @A", "from": "User",
                     "compatible_printers": ["Mein B"]}, "p1.json"),
        # Vorlage als eigenes Profil mit Zuordnung, davon abgeleitete Profile ohne eigene Zuordnung
        # (so legt OrcaSlicer z. B. „process template @Drucker“ und darauf aufbauende Prozesse an)
        ("process", {"name": "Vorlage @Mein B", "inherits": "", "from": "User",
                     "compatible_printers": ["Mein B"]}, "p2.json"),
        ("process", {"name": "Lowrider @Mein B", "inherits": "Vorlage @Mein B", "from": "User"}, "p3.json"),
        ("filament", {"name": "PLA-Vorlage @Mein A", "inherits": "", "from": "User",
                      "compatible_printers": ["Mein A"]}, "f5.json"),
        ("filament", {"name": "PLA von Vorlage", "inherits": "PLA-Vorlage @Mein A", "from": "User"}, "f6.json"),
    ], ["Test"])
    imp = json.loads(store._user_path("filament", "PLA A und B").read_text())
    assert imp.get("_machine") == "Mein A" and imp["compatible_printers"] == ["Mein A", B], imp

    # 2) In der Web-App gespeichert (nur _machine, kein compatible_printers)
    store.save_user("filament", "PLA web Mein A", "fdm_filament_common", {"x": 1}, "Mein A")
    store.save_user("filament", "PLA web A", "fdm_filament_common", {"x": 1}, A)

    # 3) Von OrcaSlicer übernommen ohne _machine, Kompatibilität nur vom Systemprofil geerbt
    store.save_user("filament", "PLA erbt @B", "Test PLA @B", {"x": 1})

    expect = {
        A: {"PLA für alle", "PLA web A"},
        B: {"PLA A und B", "PLA für alle", "PLA erbt @B"},
        "Mein A": {"PLA nur Mein A", "PLA A und B", "PLA für alle", "PLA web Mein A", "PLA web A",
                   "PLA-Vorlage @Mein A", "PLA von Vorlage"},
        # direktes Elternprofil „Mein A“ zählt, A als Großelternteil nicht mehr für compatible_printers
        "Mein A Kopie": {"PLA nur Mein A", "PLA A und B", "PLA für alle", "PLA web Mein A", "PLA web A",
                         "PLA-Vorlage @Mein A", "PLA von Vorlage"},
        "Mein B": {"PLA nur Mein B", "PLA A und B", "PLA für alle", "PLA erbt @B"},
    }
    ok = True
    for m, want in expect.items():
        got = names(store, "filament", m)
        print(f"{m:14} → {sorted(got)}")
        if got != want:
            ok = False
            print(f"   FEHLER: erwartet {sorted(want)}")

    # Prozess: nur bei „Mein B“, nicht bei A/„Mein A“ (obwohl das Elternprofil für A gedacht ist)
    for m, want in ((A, set()), ("Mein A", set()), ("Mein B", {"Prozess nur Mein B", "Vorlage @Mein B", "Lowrider @Mein B"}), (B, set())):
        got = names(store, "process", m)
        print(f"Prozess {m:14} → {sorted(got)}")
        if got != want:
            ok = False
            print(f"   FEHLER: erwartet {sorted(want)}")

    # Systemprofile unverändert: Test PLA @A bei A und bei eigenem Drucker, der von A erbt
    sysA = {p["name"] for p in store.list("filament", "Mein A") if p["system"]}
    assert sysA == {"Test PLA @A"}, sysA

    # Ohne gewählten Drucker: alles sichtbar
    assert len(names(store, "filament", None)) == 9

    assert ok, "Profilfilterung falsch"
    print("OK – Profilfilterung wie in OrcaSlicer")
