"""Orca-Profile: System-Profile (aus der Orca-Installation) + eigene Profile (in /data).

Eigene Profile werden wie in OrcaSlicer gespeichert: "inherits" = Elternprofil,
dazu nur die geänderten Werte. Zum Slicen wird die Kette vollständig aufgelöst.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

TYPES = ("machine", "process", "filament")
LIBRARY = "OrcaFilamentLibrary"  # allgemeine Filamente (Generic …), immer geladen
DEFAULT_VENDORS = ["Elegoo"]
META_KEYS = {"inherits", "instantiation", "setting_id", "from", "type", "name", "is_custom_defined",
             "compatible_printers", "compatible_printers_condition", "compatible_prints",
             "compatible_prints_condition", "version", "filament_id", "base_id", "renamed_from"}


class ProfileStore:
    def __init__(self, system_dir: Path, user_dir: Path, vendors: list[str] | None = None):
        self.system_dir = Path(system_dir)
        self.user_dir = Path(user_dir)
        for t in TYPES:
            (self.user_dir / t).mkdir(parents=True, exist_ok=True)
        self.set_vendors(vendors or DEFAULT_VENDORS)

    # ------------------------------------------------------------ Hersteller
    def set_vendors(self, vendors: list[str]):
        """Nur die Profile der gewählten Hersteller laden (spart RAM; Orca bringt über 70 mit)."""
        self.vendors = [v for v in dict.fromkeys(vendors) if (self.system_dir / f"{v}.json").exists()] or \
            [v for v in DEFAULT_VENDORS if (self.system_dir / f"{v}.json").exists()]
        self._index: dict[str, dict[str, Path]] = {t: {} for t in TYPES}
        self._cache: dict[Path, dict] = {}
        self._load_index()

    def available_vendors(self) -> list[dict]:
        """Alle Hersteller, die Orca mitbringt (für den Einrichtungsassistenten)."""
        out = []
        for f in sorted(self.system_dir.glob("*.json")):
            if f.stem == LIBRARY:
                continue
            try:
                v = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            models = v.get("machine_model_list") or []
            if not models:
                continue
            label = {"BBL": "Bambu Lab", "Custom": "Eigener Drucker (Custom)"}.get(f.stem, v.get("name") or f.stem)
            out.append({"id": f.stem, "name": label, "models": len(models)})
        return sorted(out, key=lambda x: x["name"].lower())

    def vendor_printers(self, vendor: str) -> list[dict]:
        """Druckerprofile eines Herstellers, gruppiert nach Modell (z. B. Düsengrößen)."""
        vf = self.system_dir / f"{vendor}.json"
        if not vf.exists():
            raise KeyError(f"Hersteller unbekannt: {vendor}")
        v = json.loads(vf.read_text(encoding="utf-8"))
        res = []
        for e in v.get("machine_list", []):
            try:
                d = json.loads((self.system_dir / vendor / e["sub_path"]).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if d.get("instantiation") != "true":
                continue
            nd = d.get("nozzle_diameter")
            res.append({"name": e["name"], "model": d.get("printer_model") or e["name"],
                        "nozzle": nd[0] if isinstance(nd, list) and nd else nd or ""})
        return sorted(res, key=lambda x: (x["model"].lower(), str(x["nozzle"])))

    def find_vendor(self, t: str, name: str) -> str | None:
        """Welcher Hersteller bringt dieses Systemprofil mit? (für Importe von anderen Druckern)"""
        key = {"machine": "machine_list", "process": "process_list", "filament": "filament_list"}[t]
        for f in sorted(self.system_dir.glob("*.json")):
            if f.stem == LIBRARY:
                continue
            try:
                v = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            if any(e.get("name") == name for e in v.get(key, [])):
                return f.stem
        return None

    # ------------------------------------------------------------ System
    def _load_index(self):
        for vendor in [*self.vendors, LIBRARY]:
            vfile = self.system_dir / f"{vendor}.json"
            if not vfile.exists():
                continue
            v = json.loads(vfile.read_text(encoding="utf-8"))
            for t, key in (("machine", "machine_list"), ("process", "process_list"), ("filament", "filament_list")):
                for e in v.get(key, []):
                    self._index[t].setdefault(e["name"], self.system_dir / vendor / e["sub_path"])

    def _read(self, path: Path) -> dict:
        if path not in self._cache:
            self._cache[path] = json.loads(path.read_text(encoding="utf-8"))
        return self._cache[path]

    def _user_path(self, t: str, name: str) -> Path:
        safe = re.sub(r'[\\/:*?"<>|]', "_", name)
        return self.user_dir / t / f"{safe}.json"

    def raw(self, t: str, name: str) -> tuple[dict, bool]:
        """(Profil-JSON, ist_system)"""
        up = self._user_path(t, name)
        if up.exists():
            return json.loads(up.read_text(encoding="utf-8")), False
        p = self._index[t].get(name)
        if p is None:
            raise KeyError(f"Profil nicht gefunden: {t}/{name}")
        return self._read(p), True

    def resolve(self, t: str, name: str) -> dict:
        chain, seen, cur = [], set(), name
        while cur:
            if cur in seen:
                break
            seen.add(cur)
            data, _ = self.raw(t, cur)
            chain.append(data)
            cur = data.get("inherits", "")
        out: dict = {}
        for data in reversed(chain):
            out.update({k: v for k, v in data.items() if k not in META_KEYS})
        return out

    # ------------------------------------------------------------ Listen
    def machine_chain(self, name: str) -> list[str]:
        """Druckerprofil + alle Elternprofile (eigene Profile erben die Kompatibilität wie in Orca)."""
        chain, cur = [], name
        while cur and cur not in chain:
            chain.append(cur)
            try:
                cur = self.raw("machine", cur)[0].get("inherits", "")
            except KeyError:
                break
        return chain

    def list(self, t: str, machine: str | None = None) -> list[dict]:
        res = []
        chain = self.machine_chain(machine) if machine else []
        for name, path in self._index[t].items():
            d = self._read(path)
            if d.get("instantiation") != "true":
                continue
            if t != "machine" and machine and not self._compatible(d, chain, name, t):
                continue
            res.append({"name": name, "system": True})
        for f in sorted((self.user_dir / t).glob("*.json")):
            d = json.loads(f.read_text(encoding="utf-8"))
            if t != "machine" and machine:
                base_machine = d.get("_machine")
                cp = d.get("compatible_printers")
                if not cp and not base_machine:  # z. B. aus OrcaSlicer übernommen: Kompatibilität vom Elternprofil
                    cp = self._inherited_cp(t, d)
                if cp:
                    # Wie OrcaSlicer: nur der gewählte Drucker oder sein direktes Elternprofil zählt
                    # (nicht gemeinsame Grundprofile wie fdm_machine_common)
                    if not any(m in cp for m in chain[:2]):
                        continue
                elif base_machine and base_machine not in chain:
                    # Nur in eine Richtung: gewählter Drucker ist _machine oder erbt davon
                    continue
            res.append({"name": d.get("name", f.stem), "system": False, "inherits": d.get("inherits", "")})
        return res

    def _inherited(self, t: str, d: dict, key: str):
        seen = set()
        while d is not None:
            if d.get(key):
                return d[key]
            parent = d.get("inherits")
            if not parent or parent in seen or parent not in self._index[t]:
                return None
            seen.add(parent)
            d = self._read(self._index[t][parent])
        return None

    def _inherited_cp(self, t: str, d: dict):
        """compatible_printers über die ganze Elternkette – auch über eigene Elternprofile
        (z. B. „process template @Drucker“ mit Zuordnung, davon abgeleitete Prozesse ohne)."""
        seen = set()
        while d is not None:
            if d.get("compatible_printers"):
                return d["compatible_printers"]
            parent = d.get("inherits")
            if not parent or parent in seen:
                return None
            seen.add(parent)
            try:
                d = self.raw(t, parent)[0]
            except KeyError:
                return None
        return None

    def _compatible(self, d: dict, chain: list[str], name: str, t: str) -> bool:
        cp = self._inherited(t, d, "compatible_printers")
        if cp:
            return any(m in cp for m in chain)
        if t == "filament":
            # Bibliothek: nur generische Filamente und die der gewählten Hersteller, sonst wird die Liste riesig
            return name.startswith("Generic") or any(name.startswith(v) for v in self.vendors)
        return any(v.lower() in name.lower() for v in self.vendors)

    # ------------------------------------------------------------ Eigene Profile
    def save_user(self, t: str, name: str, inherits: str, values: dict, machine: str | None = None) -> dict:
        """Speichert nur die Werte, die vom Elternprofil abweichen (wie Orca)."""
        if name in self._index[t]:
            raise ValueError("Name ist bereits ein Systemprofil – bitte anderen Namen wählen.")
        parent = self.resolve(t, inherits) if inherits else {}
        diff = {k: v for k, v in values.items() if k not in META_KEYS and parent.get(k) != v}
        data = {"type": t, "name": name, "inherits": inherits, "from": "User", "instantiation": "true", **diff}
        if machine and t != "machine":
            data["_machine"] = machine
        self._user_path(t, name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return data

    def delete_user(self, t: str, name: str):
        p = self._user_path(t, name)
        if not p.exists():
            raise KeyError("Nur eigene Profile können gelöscht werden.")
        p.unlink()

    def detail(self, t: str, name: str) -> dict:
        data, system = self.raw(t, name)
        inherits = data.get("inherits", "")
        own = {k: v for k, v in data.items() if k not in META_KEYS and not k.startswith("_")}
        return {"type": t, "name": name, "system": system, "inherits": inherits,
                "values": self.resolve(t, name), "own": own}

    # ------------------------------------------------------------ Für die CLI
    def flattened(self, t: str, name: str, overrides: dict | None = None) -> dict:
        cfg = self.resolve(t, name)
        cfg = {k: v for k, v in cfg.items() if not k.startswith("_")}
        if overrides:
            for k, v in overrides.items():
                base = cfg.get(k)
                if isinstance(base, list) and not isinstance(v, list):
                    v = [v] * max(1, len(base))
                elif base is not None and not isinstance(base, list) and isinstance(v, list):
                    v = v[0] if v else ""
                cfg[k] = v
        cfg.update({"type": t, "name": f"{name}", "from": "User", "inherits": "",
                    "compatible_printers": [], "compatible_printers_condition": "",
                    "compatible_prints": [], "compatible_prints_condition": ""})
        if t == "process":
            cfg.setdefault("print_settings_id", name)
        elif t == "filament":
            cfg.setdefault("filament_settings_id", [name])
        elif t == "machine":
            cfg.setdefault("printer_settings_id", name)
        return cfg
