"""Orca Mobile Server – FastAPI-Backend für die Android-App und die Weboberfläche."""
from __future__ import annotations

import asyncio
import json
import os
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

import numpy as np

from .housekeeping import ModelStore, cleanup, storage_info
import logging

from . import calib, gcode, meshes, nas, orca_cloud, profile_io, sdcp
from .printers import CLASSES as PRINTER_CLASSES, TYPES as PRINTER_TYPES, PrinterHub, slug
from .printqueue import PrintQueue
from .profiles import TYPES, ProfileStore
from .slicer import Slicer, safe_filename

APP_DIR = Path(__file__).parent
log = logging.getLogger("orca")
DATA = Path(os.environ.get("DATA_DIR", "/data"))
PROFILES = Path(os.environ.get("ORCA_PROFILES", "/opt/orca/resources/profiles"))
OPTIONS_FILE = DATA / "options.json"  # vom HA-Supervisor
STATE_FILE = DATA / "state.json"
MODELS = DATA / "models"
MODELS.mkdir(parents=True, exist_ok=True)

def _initial_vendors() -> list[str]:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8")).get("vendors") or ["Elegoo"]
    except (OSError, ValueError):
        return ["Elegoo"]


store = ProfileStore(PROFILES, DATA / "profiles", _initial_vendors())
slicer = Slicer(store, DATA / "jobs")
printer = PrinterHub()  # aktive Drucker-Anbindung (Elegoo, Moonraker, OctoPrint, PrusaLink, keine)
models = ModelStore(MODELS)  # nur die zuletzt benutzten Modelle im RAM
upload_progress: dict[str, dict] = {}
queue = PrintQueue(DATA, printer, slicer, OPTIONS_FILE)

DEFAULT_STATE = {"machine": "Elegoo Centauri Carbon 0.4 nozzle", "process": "", "filament": "",
                 "bed_type": "Textured PEI Plate", "printer_ip": "", "plate": [],
                 "leveling": True, "timelapse": False,
                 "quick": {"mode": "profile", "supports": "profile", "brim": "profile", "ironing": False},
                 "slots": [], "flush_factor": 1.0, "plates": 1, "plate_active": 0,
                 "vendors": ["Elegoo"], "connection": None, "setup_done": False,
                 "printers": [], "active_printer": None, "printer_sel": {}, "plate_names": {}}

SEL_KEYS = ("machine", "process", "filament", "bed_type", "slots", "quick", "flush_factor")


def load_state() -> dict:
    st = dict(DEFAULT_STATE)
    if STATE_FILE.exists():
        saved = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        st.update(saved)
        if "setup_done" not in saved:  # bestehende Installationen (vor dem Assistenten): schon eingerichtet
            st["setup_done"] = True
    if not st.get("printer_ip") and OPTIONS_FILE.exists():
        st["printer_ip"] = json.loads(OPTIONS_FILE.read_text()).get("printer_ip", "")
    return st


def connection_of(st: dict) -> dict:
    """Drucker-Anbindung aus dem Zustand; ältere Installationen haben nur printer_ip (Elegoo)."""
    c = st.get("connection")
    if isinstance(c, dict) and c.get("type"):
        return c
    return {"type": "sdcp", "host": st.get("printer_ip") or ""}


def ha_printers() -> list[dict]:
    """Drucker aus der Add-on-Konfiguration (Einstellungen → Apps → Orca Server → Konfiguration)."""
    try:
        opts = json.loads(OPTIONS_FILE.read_text()) if OPTIONS_FILE.exists() else {}
    except ValueError:
        opts = {}
    out = []
    for p in opts.get("printers") or []:
        if not isinstance(p, dict) or not p.get("name"):
            continue
        out.append({"id": slug(p["name"]), "name": p["name"], "type": p.get("type") or "sdcp", "host": p.get("host") or "",
                    "api_key": p.get("api_key") or "", "user": p.get("user") or "", "password": p.get("password") or "",
                    "vendor": p.get("vendor") or "", "machine": p.get("profile") or "", "source": "ha"})
    return out


def printers_of(st: dict) -> list[dict]:
    """Alle Drucker: aus der HA-Konfiguration + in der App angelegte. Ältere Installationen: ein Elegoo aus printer_ip."""
    res = {p["id"]: p for p in ha_printers()}
    for p in st.get("printers") or []:
        if isinstance(p, dict) and p.get("name"):
            pid = p.get("id") or slug(p["name"])
            res.setdefault(pid, {**p, "id": pid, "source": "app"})
    if not res and (st.get("setup_done") or st.get("printer_ip")):
        c = connection_of(st)
        res["centauri-carbon"] = {"id": "centauri-carbon", "name": "Centauri Carbon", **c, "vendor": "Elegoo",
                                  "machine": st.get("machine") or "", "source": "app"}
    return list(res.values())


def apply_printers(st: dict):
    plist = printers_of(st)
    printer.configure(plist, st.get("active_printer"))
    printer.names = {p["id"]: p["name"] for p in plist}
    vendors = [p["vendor"] for p in plist if p.get("vendor")] + list(st.get("vendors") or [])
    if vendors and set(vendors) != set(store.vendors):
        store.set_vendors(vendors)


def public_state(st: dict) -> dict:
    """Zustand für die App: Passwörter/Schlüssel nicht mitschicken, Druckerliste ergänzt."""
    plist = [{k: v for k, v in p.items() if k not in ("api_key", "password")} | {"has_secret": bool(p.get("api_key") or p.get("password"))}
             for p in printers_of(st)]
    out = dict(st)
    out["printer_list"] = plist
    out["active_printer"] = printer.active
    out["printers"] = [{k: v for k, v in p.items() if k not in ("api_key", "password")} for p in st.get("printers") or []]
    return out


def save_state(st: dict):
    STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


def keep_days() -> float:
    try:
        return float(json.loads(OPTIONS_FILE.read_text()).get("keep_days", 14)) if OPTIONS_FILE.exists() else 14.0
    except (ValueError, TypeError):
        return 14.0


async def housekeeping_loop():
    """Beim Start und dann alle 6 Stunden: alte Aufträge und unbenutzte Modelle löschen."""
    await asyncio.sleep(60)
    while True:
        try:
            r = cleanup(slicer, queue, models, _state_for_cleanup(), keep_days())
            if r["jobs"] or r["models"]:
                print(f"Aufgeräumt: {r['jobs']} Aufträge, {r['models']} Modelle (älter als {keep_days():g} Tage)", flush=True)
        except Exception as ex:  # noqa: BLE001
            print("Aufräumen fehlgeschlagen:", ex, flush=True)
        await asyncio.sleep(6 * 3600)


@asynccontextmanager
async def lifespan(_app):
    st = load_state()
    apply_printers(st)
    task = asyncio.create_task(queue.run())
    hk = asyncio.create_task(housekeeping_loop())
    yield
    task.cancel()
    hk.cancel()


app = FastAPI(title="Orca Mobile Server", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=2000)

META = json.loads((APP_DIR / "data/settings_meta.json").read_text(encoding="utf-8"))
INGRESS_IP = "172.30.32.2"  # HA-Supervisor (Seitenleiste) – immer erlaubt


def _token() -> str:
    if OPTIONS_FILE.exists():
        try:
            return json.loads(OPTIONS_FILE.read_text()).get("access_token") or ""
        except ValueError:
            return ""
    return os.environ.get("ACCESS_TOKEN", "")


def _error_response(ex: Exception) -> JSONResponse:
    """Unerwartete Fehler als saubere Antwort – sonst schließt uvicorn die Verbindung und die
    nächste Anfrage der App scheitert mit „Failed to fetch“."""
    if isinstance(ex, KeyError):
        return JSONResponse({"detail": f"Nicht gefunden: {str(ex).strip(chr(39))}"}, status_code=404)
    if isinstance(ex, (ValueError, TypeError)):
        return JSONResponse({"detail": f"Ungültige Eingabe: {ex}"}, status_code=400)
    return JSONResponse({"detail": f"Interner Fehler: {ex}"}, status_code=500)


@app.middleware("http")
async def errors(request, call_next):
    try:
        return await call_next(request)
    except Exception as ex:  # noqa: BLE001
        if isinstance(ex, (KeyError, ValueError, TypeError)):
            log.warning("Ungültige Anfrage %s %s: %s", request.method, request.url.path, ex)
        else:
            log.exception("Fehler bei %s %s", request.method, request.url.path)
        return _error_response(ex)


LOOPBACK = {"127.0.0.1", "::1"}


@app.middleware("http")
async def auth(request, call_next):
    tok = _token()
    host = request.client and request.client.host
    # Orca CAD auf demselben Gerät darf fertige Teile ohne Token abliefern (nur /api/cad/…)
    local_cad = host in LOOPBACK and request.url.path.startswith("/api/cad/")
    if tok and host != INGRESS_IP and not local_cad:
        given = (request.headers.get("x-orca-token") or request.cookies.get("orca_token")
                 or request.query_params.get("token"))
        if given != tok:
            return JSONResponse({"detail": "Zugangs-Token fehlt oder ist falsch"}, status_code=401)
        resp = await call_next(request)
        if request.query_params.get("token"):
            resp.set_cookie("orca_token", tok, max_age=3600 * 24 * 365, httponly=True, samesite="lax")
        return resp
    return await call_next(request)


# ---------------------------------------------------------------- Allgemein
@app.get("/api/info")
def info():
    return {"orca_version": META["orca_version"], "profiles_found": PROFILES.exists(),
            "orca_bin": os.path.exists(os.environ.get("ORCA_BIN", "/opt/orca/AppRun"))}


@app.get("/api/meta")
def meta():
    return META


@app.get("/api/state")
def get_state():
    return public_state(load_state())


@app.put("/api/state")
async def put_state(patch: dict = Body(...)):
    st = load_state()
    old_active = printer.active
    patch = {k: v for k, v in patch.items() if k in DEFAULT_STATE}
    for k, v in patch.items():  # falscher Datentyp (z. B. Text statt Liste) -> abweisen statt Zustand zu zerstören
        d = DEFAULT_STATE[k]
        bad = (isinstance(d, (list, dict, bool, str)) and not isinstance(v, type(d)) and not (isinstance(d, str) and v is None and k not in ("machine",))) \
            or (k == "active_printer" and v is not None and not isinstance(v, str))
        if bad:
            raise HTTPException(400, f"Ungültiger Wert für „{k}“")
    if any(not isinstance(p, dict) for p in patch.get("printers") or []):
        raise HTTPException(400, "Ungültige Druckerliste")
    if "printers" in patch:
        # Passwörter/Schlüssel, die die App nicht kennt (leer gelassen), aus dem gespeicherten Eintrag übernehmen
        old = {p.get("id"): p for p in st.get("printers") or []}
        for p in patch["printers"]:
            p["id"] = p.get("id") or slug(p.get("name"))
            for k in ("api_key", "password"):
                if not p.get(k) and old.get(p["id"], {}).get(k):
                    p[k] = old[p["id"]][k]
    new_active = patch.pop("active_printer", None)
    st.update(patch)
    if "printer_ip" in patch and connection_of(st).get("type") == "sdcp":
        st["connection"] = {**connection_of(st), "host": st["printer_ip"]}
        for p in st.get("printers") or []:
            if p.get("id") == (old_active or "") and p.get("type") == "sdcp":
                p["host"] = st["printer_ip"]
    if new_active and new_active != old_active:
        # Auswahl (Drucker-/Prozess-/Filamentprofil, Slots …) je Drucker merken und beim Wechsel tauschen
        sel = st.setdefault("printer_sel", {})
        if old_active:
            sel[old_active] = {k: st.get(k) for k in SEL_KEYS}
        nxt = next((p for p in printers_of(st) if p["id"] == new_active), None)
        if nxt:
            if sel.get(new_active):
                st.update(sel[new_active])
            elif nxt.get("machine"):
                st.update({"machine": nxt["machine"], "process": "", "filament": "", "slots": []})
        st["active_printer"] = new_active
    save_state(st)
    if {"printers", "printer_ip", "connection", "vendors"} & set(patch) or new_active:
        apply_printers(st)
    return public_state(st)


# ---------------------------------------------------------------- Profile
def _check_type(t):
    if t not in TYPES:
        raise HTTPException(404, "Unbekannter Profiltyp")


@app.get("/api/presets/{t}")
def presets(t: str, machine: str | None = None):
    _check_type(t)
    return store.list(t, machine)


@app.get("/api/presets/{t}/{name:path}")
def preset(t: str, name: str):
    _check_type(t)
    try:
        return store.detail(t, name)
    except KeyError as ex:
        raise HTTPException(404, str(ex)) from ex


@app.put("/api/presets/{t}/{name:path}")
def save_preset(t: str, name: str, body: dict = Body(...)):
    _check_type(t)
    try:
        return store.save_user(t, name, body.get("inherits", ""), body.get("values", {}), body.get("machine"))
    except (ValueError, KeyError) as ex:
        raise HTTPException(400, str(ex)) from ex


@app.delete("/api/presets/{t}/{name:path}")
def delete_preset(t: str, name: str):
    _check_type(t)
    try:
        store.delete_user(t, name)
    except KeyError as ex:
        raise HTTPException(400, str(ex)) from ex
    return {"ok": True}


# ---------------------------------------------------------------- Modelle
# ---------------------------------------------------------------- Orca Cloud (Beta, inoffiziell)
_cloud = None


def cloud():
    global _cloud
    if _cloud is None:
        _cloud = orca_cloud.OrcaCloud(DATA, {k: v.get("type") for k, v in META.get("options", {}).items()})
    return _cloud


def _cloud_call(fn):
    async def run(*a, **kw):
        try:
            return await fn(*a, **kw)
        except orca_cloud.CloudError as ex:
            raise HTTPException(400, str(ex)) from ex
        except httpx.HTTPError as ex:
            raise HTTPException(502, f"Orca Cloud nicht erreichbar ({type(ex).__name__}). Hat Home Assistant Internet?") from ex
    return run


@app.get("/api/cloud/status")
def cloud_status():
    return cloud().status()


@app.post("/api/cloud/login")
async def cloud_login(body: dict = Body(...)):
    if not body.get("email") or not body.get("password"):
        raise HTTPException(400, "Bitte E-Mail und Passwort eingeben")
    await _cloud_call(cloud().login_password)(body["email"], body["password"])
    return cloud().status()


@app.post("/api/cloud/oauth/start")
def cloud_oauth_start(body: dict = Body(...)):
    try:
        return {"url": cloud().oauth_start(str(body.get("provider", "")))}
    except orca_cloud.CloudError as ex:
        raise HTTPException(400, str(ex)) from ex


@app.post("/api/cloud/oauth/finish")
async def cloud_oauth_finish(body: dict = Body(...)):
    await _cloud_call(cloud().oauth_finish)(str(body.get("url", "")))
    return cloud().status()


@app.post("/api/cloud/logout")
def cloud_logout():
    cloud().logout()
    return cloud().status()


@app.post("/api/cloud/pull")
async def cloud_pull():
    """Cloud → Handy: eigene Profile aus Orca Cloud übernehmen (gleichnamige Profile hier werden aktualisiert)."""
    items = await _cloud_call(cloud().pull)()
    st = load_state()
    res = profile_io.import_profiles(store, items, list(st.get("vendors") or []), overwrite=True)
    if res["vendors_added"]:
        st["vendors"] = list(dict.fromkeys([*(st.get("vendors") or []), *res["vendors_added"]]))
        save_state(st)
    for x in res["imported"]:
        p = store._user_path(x["type"], x["name"])
        if p.exists():
            cloud().mark_synced(x["type"], x["name"], p.stat().st_mtime)
    return {**res, "cloud_count": len(items)}


@app.post("/api/cloud/push")
async def cloud_push():
    """Handy → Cloud: neue oder hier geänderte eigene Profile hochladen. Löscht nie etwas in der Cloud."""
    todo = []
    for t in ("machine", "process", "filament"):
        for f in sorted((store.user_dir / t).glob("*.json")):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            name = d.get("name") or f.stem
            if cloud().needs_push(t, name, f.stat().st_mtime):
                todo.append((t, {**d, "name": name}, f))
    if not todo:
        return {"pushed": [], "conflicts": [], "failed": [], "note": "Nichts Neues zum Hochladen"}
    res = await _cloud_call(cloud().push)([(t, d) for t, d, _ in todo])
    for t, d, f in todo:
        if d["name"] in res["pushed"]:
            cloud().mark_synced(t, d["name"], f.stat().st_mtime)
    return res


@app.post("/api/profiles/import")
async def profiles_import(file: UploadFile = File(...)):
    """Eigene OrcaSlicer-Profile vom PC übernehmen (Preset-Bundle, ZIP, JSON oder Orca-Projekt)."""
    data = await file.read()
    if not data:
        raise HTTPException(400, "Die Datei ist leer")
    if len(data) > 50 * 1024 * 1024:
        raise HTTPException(400, "Datei zu groß für ein Profilpaket (max. 50 MB)")
    try:
        items = profile_io.collect(data, file.filename or "profil.json")
    except (ValueError, KeyError, UnicodeDecodeError) as ex:
        raise HTTPException(400, str(ex)) from ex
    st = load_state()
    res = profile_io.import_profiles(store, items, list(st.get("vendors") or []))
    if res["vendors_added"]:
        st["vendors"] = list(dict.fromkeys([*(st.get("vendors") or []), *res["vendors_added"]]))
        save_state(st)
    return res


@app.get("/api/profiles/export")
def profiles_export():
    data, n = profile_io.export_zip(store)
    if not n:
        raise HTTPException(400, "Noch keine eigenen Profile vorhanden – erst ein Profil speichern oder importieren.")
    fn = f"Orca-Mobile-Profile-{uuid.uuid4().hex[:6]}.zip"
    (EXPORTS / fn).write_bytes(data)
    return {"url": f"api/exports/{fn}", "count": n}


@app.post("/api/models")
async def upload_model(file: UploadFile = File(...)):
    data = await file.read()
    try:
        loaded = await asyncio.to_thread(meshes.load_any, data, file.filename or "modell.stl")
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(400, f"Datei konnte nicht gelesen werden: {ex}") from ex
    return [store_model(m) for m in loaded]


@app.get("/api/nas")
def nas_list(path: str = ""):
    """Ordner im Netzwerkspeicher (HA: Einstellungen › System › Speicher, Verwendung „Teilen“)."""
    if not nas.available():
        return {"available": False, "path": "", "dirs": [], "files": []}
    try:
        return {"available": True, **nas.list_dir(path)}
    except nas.NasError as ex:
        raise HTTPException(400, str(ex)) from ex


@app.post("/api/nas/import")
async def nas_import(body: dict = Body(...)):
    try:
        data, name = await asyncio.to_thread(nas.read_model, str(body.get("path") or ""))
    except nas.NasError as ex:
        raise HTTPException(400, str(ex)) from ex
    try:
        loaded = await asyncio.to_thread(meshes.load_any, data, name)
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(400, f"Datei konnte nicht gelesen werden: {ex}") from ex
    return [store_model(m) for m in loaded]


def store_model(m: meshes.Mesh) -> dict:
    m.center_on_origin()
    mid = uuid.uuid4().hex[:10]
    (MODELS / f"{mid}.stl").write_bytes(m.to_stl())
    if m.painted:
        (MODELS / f"{mid}.paint").write_text(json.dumps(m.paint))
    for layer in ("supports", "seam"):
        if m.layer_painted(layer):
            (MODELS / f"{mid}.{layer}").write_text(json.dumps(m.layer(layer)))
    mn, mx = m.bbox
    meta_d = {"id": mid, "name": m.name, "size": (mx - mn).round(3).tolist(), "triangles": int(len(m.faces)),
              "extruder": m.extruder, "painted": m.painted,
              "painted_supports": m.layer_painted("supports"), "painted_seam": m.layer_painted("seam"),
              "colors_used": sorted({int(x) for x in m.face_extruders()} - {0}) if m.painted else []}
    (MODELS / f"{mid}.json").write_text(json.dumps(meta_d, ensure_ascii=False), encoding="utf-8")
    models[mid] = m
    return meta_d


@app.get("/api/models/{mid}/colors")
def model_colors(mid: str, layer: str = "color"):
    m = models.get(mid)
    if not m:
        raise HTTPException(404)
    data = m.face_extruders() if layer == "color" else m.layer_states(layer)
    return Response(data.tobytes(), media_type="application/octet-stream")


@app.put("/api/models/{mid}/paint")
async def model_paint(mid: str, request: Request, layer: str = "color"):
    """Bemalung aus der App je Dreieck. Farbe: Filament-Nummer (0 = Objekt-Filament).
    Stützen/Naht: 0 = nichts, 1 = erzwingen, 2 = blockieren (wie in Orca)."""
    if layer not in ("color", "supports", "seam"):
        raise HTTPException(400, "Unbekannte Mal-Ebene")
    m = models.get(mid)
    if not m:
        raise HTTPException(404, "Modell fehlt")
    data = np.frombuffer(await request.body(), dtype=np.uint8)
    if len(data) != len(m.faces):
        raise HTTPException(400, f"Falsche Anzahl Dreiecke ({len(data)} statt {len(m.faces)})")
    old = m.layer(layer) or [""] * len(m.faces)
    # unveränderte Dreiecke behalten ihre (evtl. fein unterteilte) Original-Bemalung
    new = [old[i] if meshes.paint_extruder(old[i]) == int(e) else (meshes.paint_code(int(e)) if e else "")
           for i, e in enumerate(data)]
    ext = "paint" if layer == "color" else layer
    if any(new):
        if layer == "color":
            m.paint = new
        else:
            setattr(m, layer, new)
        (MODELS / f"{mid}.{ext}").write_text(json.dumps(new))
    else:
        if layer == "color":
            m.paint = None
        else:
            setattr(m, layer, None)
        (MODELS / f"{mid}.{ext}").unlink(missing_ok=True)
    meta_p = MODELS / f"{mid}.json"
    meta_d = json.loads(meta_p.read_text(encoding="utf-8"))
    meta_d["painted"] = m.painted
    meta_d["painted_supports"], meta_d["painted_seam"] = m.layer_painted("supports"), m.layer_painted("seam")
    meta_d["colors_used"] = sorted({int(x) for x in m.face_extruders()} - {0}) if m.painted else []
    meta_p.write_text(json.dumps(meta_d, ensure_ascii=False), encoding="utf-8")
    return meta_d


@app.post("/api/models/{mid}/subdivide")
async def model_subdivide(mid: str, body: dict = Body(default={})):
    """Feiner unterteilen, damit sich kleine Bereiche bemalen lassen. Ergibt ein neues Modell."""
    m = models.get(mid)
    if not m:
        raise HTTPException(404, "Modell fehlt")
    n = await asyncio.to_thread(meshes.subdivide, m, float(body.get("max_edge", 2.0)))
    if len(n.faces) == len(m.faces):
        raise HTTPException(400, "Das Modell ist bereits fein genug unterteilt.")
    n.extruder = m.extruder
    mn, mx = m.bbox
    info = store_model(n)
    info["center_shift"] = [0, 0]
    return info


@app.get("/api/models/{mid}/info")
def model_info(mid: str):
    p = MODELS / f"{mid}.json"
    if not p.exists():
        raise HTTPException(404)
    return json.loads(p.read_text(encoding="utf-8"))


@app.post("/api/models/{mid}/cut")
async def model_cut(mid: str, body: dict = Body(...)):
    from . import cut
    m = models.get(mid)
    if not m:
        raise HTTPException(404, "Modell fehlt")
    mat = np.array(body["matrix"], dtype=np.float64).reshape(4, 4).T
    try:
        parts = await asyncio.to_thread(cut.cut, m, mat, body.get("axis", "z"), float(body["value"]), bool(body.get("flip", True)))
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(400, str(ex)) from ex
    res = []
    for p in parts:
        mn, mx = p.bbox
        center = [(mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2]
        p.extruder = m.extruder
        info = store_model(p)
        info["center"] = center
        res.append(info)
    return res


# ---------------------------------------------------------------- Objekt-Werkzeuge (wie Orca)
def _world(mesh: meshes.Mesh, matrix) -> meshes.Mesh:
    """Modell mit der Platzierungs-Matrix der App (three.js, spaltenweise) in Plattenkoordinaten umrechnen."""
    mat = np.array(matrix, dtype=np.float64).reshape(4, 4).T
    v = (np.c_[mesh.vertices, np.ones(len(mesh.vertices))] @ mat.T)[:, :3]
    f = mesh.faces if np.linalg.det(mat[:3, :3]) > 0 else mesh.faces[:, [0, 2, 1]]
    out = meshes.Mesh(mesh.name, v, f, mesh.paint, mesh.extruder)
    out.supports, out.seam = mesh.supports, mesh.seam
    return out


def _placed(m: meshes.Mesh) -> dict:
    mn, mx = m.bbox
    center = [(mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2]
    info = store_model(m)
    info["center"] = center
    return info


def _op(fn, *a):
    from . import mesh_ops  # noqa: F401
    try:
        return fn(*a)
    except ValueError as ex:
        raise HTTPException(400, str(ex)) from ex
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(400, f"Fehlgeschlagen: {ex}") from ex


@app.get("/api/models/{mid}/check")
def model_check(mid: str):
    from . import mesh_ops
    m = models.get(mid)
    if not m:
        raise HTTPException(404, "Modell fehlt")
    return mesh_ops.mesh_info(m)


@app.post("/api/models/{mid}/split")
async def model_split(mid: str, body: dict = Body(...)):
    from . import mesh_ops
    m = models.get(mid)
    if not m:
        raise HTTPException(404, "Modell fehlt")
    parts = await asyncio.to_thread(_op, mesh_ops.split, _world(m, body["matrix"]))
    return [_placed(p) for p in parts]


@app.post("/api/models/boolean")
async def model_boolean(body: dict = Body(...)):
    """Vereinigen / Abziehen / Schnittmenge – beide Teile so, wie sie auf der Platte liegen."""
    from . import mesh_ops
    a, b = models.get(body["a"]["id"]), models.get(body["b"]["id"])
    if not a or not b:
        raise HTTPException(404, "Modell fehlt")
    I = np.eye(4)
    wa, wb = _world(a, body["a"]["matrix"]), _world(b, body["b"]["matrix"])
    # Höhe des zweiten Teils: „oben“ = in die Oberseite einprägen (Abziehen) bzw. obendrauf setzen (Vereinigen),
    # „unten“ = von unten einprägen. Sonst wie auf der Platte (beide stehen auf der Platte).
    align, op = body.get("align", "placed"), body.get("op", "union")
    az0, az1 = wa.vertices[:, 2].min(), wa.vertices[:, 2].max()
    bz0, bz1 = wb.vertices[:, 2].min(), wb.vertices[:, 2].max()
    if align == "top":
        dz = (az1 - 0.2 - bz0) if op == "union" else (az1 - bz1 + 0.01)
    elif align == "bottom":
        dz = (az0 + 0.2 - bz1) if op == "union" else (az0 - bz0 - 0.01)
    else:
        dz = 0.0
    if dz:
        wb.vertices = wb.vertices + np.array([0, 0, dz])
    res = await asyncio.to_thread(_op, mesh_ops.boolean, wa, I, wb, I, op)
    return _placed(res)


@app.post("/api/models/primitive")
def model_primitive(body: dict = Body(...)):
    from . import mesh_ops
    m = _op(mesh_ops.primitive, body.get("kind", "cube"), body.get("x", 20), body.get("y", 20), body.get("z", 20))
    return store_model(m)


@app.post("/api/models/text")
async def model_text(body: dict = Body(...)):
    from . import mesh_ops
    m = await asyncio.to_thread(_op, mesh_ops.text, body.get("text", ""), float(body.get("height", 10)), float(body.get("depth", 2)),
                                body.get("font", "sans-bold"))
    return store_model(m)


@app.post("/api/models/{mid}/simplify")
async def model_simplify(mid: str, body: dict = Body(default={})):
    from . import mesh_ops
    m = models.get(mid)
    if not m:
        raise HTTPException(404, "Modell fehlt")
    n = await asyncio.to_thread(_op, mesh_ops.simplify, m, float(body.get("tolerance", 0.05)))
    info = store_model(n)
    info["before"] = int(len(m.faces))
    return info


@app.post("/api/models/{mid}/repair")
async def model_repair(mid: str):
    from . import mesh_ops
    m = models.get(mid)
    if not m:
        raise HTTPException(404, "Modell fehlt")
    n, report = await asyncio.to_thread(_op, mesh_ops.repair, m)
    info = store_model(n)
    info["report"] = report
    return info


@app.get("/api/models/{mid}/mesh")
def model_mesh(mid: str):
    p = MODELS / f"{mid}.stl"
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, media_type="application/octet-stream")


@app.delete("/api/models/{mid}")
def delete_model(mid: str):
    models.pop(mid, None)
    for ext in ("stl", "json", "paint", "supports", "seam"):
        (MODELS / f"{mid}.{ext}").unlink(missing_ok=True)
    return {"ok": True}


# ---------------------------------------------------------------- Orca CAD (eigenes Add-on, optional)
SELF_PORT = int(os.environ.get("ORCA_PORT", "8766"))
CAD_INBOX = DATA / "cad_inbox.json"
_cad_cache: dict = {"t": 0.0, "v": None}


def _cad_urls() -> list[str]:
    """Wo Orca CAD laufen kann: Einstellung/Umgebung, sonst auf demselben Gerät.
    Die Beta nimmt zuerst „Orca CAD Beta“ (8768), dann das normale Orca CAD (8767); die stabile Version nur 8767."""
    opts = json.loads(OPTIONS_FILE.read_text()) if OPTIONS_FILE.exists() else {}
    url = opts.get("cad_url") or os.environ.get("CAD_URL")
    if url:
        return [url.rstrip("/")]
    return (["http://127.0.0.1:8768"] if SELF_PORT == 8766 else []) + ["http://127.0.0.1:8767"]


def _cad_url() -> str:
    """Das zuletzt gefundene Orca CAD (sonst das erste mögliche)."""
    v = _cad_cache["v"] or {}
    return v.get("url") or _cad_urls()[0]


@app.get("/api/cad/hello")
def cad_hello():
    """Für Orca CAD: „hier läuft ein Orca Server“ (Beta oder stabil)."""
    return {"name": "Orca Server (Beta)" if SELF_PORT == 8766 else "Orca Server", "port": SELF_PORT}


@app.get("/api/cad")
async def cad_status():
    """Ist das Add-on „Orca CAD“ da? Nur dann zeigt die Oberfläche „Bauen“ an."""
    import time
    v = _cad_cache["v"]
    if v is not None and time.time() - _cad_cache["t"] < (30 if v.get("available") else 5):
        return _cad_cache["v"]
    res = {"available": False}
    async with httpx.AsyncClient(timeout=1.5) as c:
        for url in _cad_urls():
            try:
                r = await c.get(url + "/api/info")
                if r.status_code == 200 and r.json().get("name") == "Orca CAD":
                    d = r.json()
                    port = httpx.URL(url).port or 80
                    res = {"available": True, "version": d.get("version"), "ingress_url": d.get("ingress_url"),
                           "port": port, "self_url": f"http://127.0.0.1:{SELF_PORT}", "url": url}
                    break
            except Exception:  # noqa: BLE001
                continue
    _cad_cache.update(t=time.time(), v=res)
    return res


def _inbox() -> list:
    try:
        return json.loads(CAD_INBOX.read_text(encoding="utf-8")) if CAD_INBOX.exists() else []
    except ValueError:
        return []


@app.post("/api/cad/inbox")
async def cad_inbox_put(file: UploadFile = File(...), colors: UploadFile | None = File(None), name: str = Form("CAD-Teil"),
                        design: str = Form(""), replace: str = Form("")):
    """Orca CAD liefert ein fertiges Teil ab (Farben je Dreieck = Filament-Nummer). Die Oberfläche legt es auf die Platte."""
    data = await file.read()
    try:
        m = (await asyncio.to_thread(meshes.load_any, data, "teil.stl"))[0]
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(400, f"Teil konnte nicht gelesen werden: {ex}") from ex
    m.name = (name or "CAD-Teil")[:60]
    if colors is not None:
        c = np.frombuffer(await colors.read(), dtype=np.uint8)
        if len(c) == len(m.faces) and len(c):
            used = sorted({int(x) for x in c})
            if len(used) == 1:
                m.extruder = max(1, used[0])
            else:
                m.extruder = used[0]
                m.paint = [meshes.paint_code(int(x)) if int(x) != m.extruder else "" for x in c]
    info = store_model(m)
    if re.fullmatch(r"[0-9a-f]{6,32}", design or ""):
        meta_p = MODELS / f"{info['id']}.json"
        meta_d = json.loads(meta_p.read_text(encoding="utf-8"))
        meta_d["cad_design"] = info["cad_design"] = design
        meta_p.write_text(json.dumps(meta_d, ensure_ascii=False), encoding="utf-8")
    items = _inbox()[-19:]
    items.append({"info": info, "replace": replace[:64]})
    CAD_INBOX.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "id": info["id"]}


@app.get("/api/cad/inbox")
def cad_inbox_get():
    items = _inbox()
    CAD_INBOX.unlink(missing_ok=True)
    return items


# ---------------------------------------------------------------- Android-App: Selbst-Update über das Add-on
APP_RELEASE = "https://github.com/bastiglaser/orca-mobile/releases/download/android-latest/"
_app_cache = {"t": 0.0, "v": None}


@app.get("/api/app/latest")
async def app_latest():
    """Neueste Android-App (Build-Nummer). Die App vergleicht sie mit ihrer eigenen und bietet das Update an."""
    import time
    if _app_cache["v"] is not None and time.time() - _app_cache["t"] < 3600:
        return _app_cache["v"]
    res = {"code": 0, "name": ""}
    try:
        async with httpx.AsyncClient(timeout=8, follow_redirects=True) as c:
            r = await c.get(APP_RELEASE + "version.json")
            if r.status_code == 200:
                d = r.json()
                res = {"code": int(d.get("code", 0)), "name": str(d.get("name", ""))[:40]}
    except Exception:  # noqa: BLE001
        pass  # offline: kein Update anbieten, später nochmal
    _app_cache.update(t=time.time() if res["code"] else time.time() - 3000, v=res)
    return res


@app.get("/api/app/apk")
async def app_apk():
    """Lädt die neueste APK von GitHub und reicht sie an die App weiter (klappt so auch über Nabu Casa)."""
    client = httpx.AsyncClient(timeout=httpx.Timeout(30, read=120), follow_redirects=True)
    req = client.build_request("GET", APP_RELEASE + "OrcaMobile.apk")
    r = await client.send(req, stream=True)
    if r.status_code != 200:
        await r.aclose(); await client.aclose()
        raise HTTPException(502, "Die neue App konnte nicht geladen werden")

    async def body():
        try:
            async for chunk in r.aiter_bytes(65536):
                yield chunk
        finally:
            await r.aclose(); await client.aclose()
    headers = {"Content-Disposition": 'attachment; filename="OrcaMobile.apk"'}
    if r.headers.get("content-length"):
        headers["Content-Length"] = r.headers["content-length"]
    return StreamingResponse(body(), media_type="application/vnd.android.package-archive", headers=headers)


@app.post("/api/cad/edit")
async def cad_edit(body: dict = Body(...)):
    """Teil der Platte im CAD bearbeiten: kam es aus Orca CAD, den Entwurf öffnen, sonst das Modell hinüberschicken."""
    mid = str(body.get("id", ""))
    meta_p = MODELS / f"{mid}.json"
    if not re.fullmatch(r"[0-9A-Za-z_]+", mid) or not meta_p.exists():
        raise HTTPException(404, "Modell fehlt")
    meta_d = json.loads(meta_p.read_text(encoding="utf-8"))
    url = _cad_url()
    async with httpx.AsyncClient(timeout=60) as c:
        if meta_d.get("cad_design"):
            r = await c.get(f"{url}/api/designs/{meta_d['cad_design']}")
            if r.status_code == 200:
                return {"design": meta_d["cad_design"]}
        try:
            r = await c.post(url + "/api/import", files={"file": ("modell.stl", (MODELS / f"{mid}.stl").read_bytes())},
                             data={"name": str(body.get("name") or meta_d.get("name") or "Modell")[:60]})
        except httpx.HTTPError as ex:
            raise HTTPException(502, f"Orca CAD nicht erreichbar: {ex}") from ex
    if r.status_code != 200:
        try:
            msg = r.json().get("detail")
        except ValueError:
            msg = r.text[:200]
        raise HTTPException(400, f"Orca CAD: {msg}")
    return {"design": r.json()["id"]}


# ---------------------------------------------------------------- Export & Projekte
PROJECTS = DATA / "projects"
PROJECTS.mkdir(parents=True, exist_ok=True)
EXPORTS = DATA / "exports"
EXPORTS.mkdir(parents=True, exist_ok=True)


def _save_export(data: bytes, name: str, ext: str) -> dict:
    """Export als Datei ablegen (die Android-App lädt per GET herunter); nur die letzten 10 behalten."""
    for old in sorted(EXPORTS.iterdir(), key=lambda p: p.stat().st_mtime)[:-9]:
        old.unlink(missing_ok=True)
    safe = re.sub(r"[^\w\- ]", "_", name).strip() or "Orca-Mobile"
    fn = f"{safe}-{uuid.uuid4().hex[:6]}.{ext}"
    (EXPORTS / fn).write_bytes(data)
    return {"url": f"api/exports/{fn}", "file": fn, "size": len(data)}


@app.get("/api/exports/{fn}")
def export_download(fn: str):
    p = EXPORTS / re.sub(r"[^\w\-. ]", "", fn)
    if not p.exists():
        raise HTTPException(404, "Export nicht mehr vorhanden – bitte neu exportieren")
    nice = re.sub(r"-[0-9a-f]{6}(\.\w+)$", r"\1", p.name)
    return FileResponse(p, filename=nice, media_type={".3mf": "model/3mf", ".zip": "application/zip"}.get(p.suffix, "model/stl"))


PROJECT_KEYS = ("plate", "plates", "slots", "quick", "machine", "process", "filament", "bed_type", "flush_factor", "active_printer")


@app.post("/api/export/3mf")
async def export_3mf(req: dict = Body(...)):
    """Platte als OrcaSlicer-Projekt (3MF) – mit Profilen, Objekt-Einstellungen, Bemalung, Modifiern, Höhenbereichen."""
    import tempfile
    if not req.get("objects"):
        raise HTTPException(400, "Keine Teile auf der Platte")
    for o in req["objects"]:
        if o["id"] not in models:
            raise HTTPException(400, "Modell fehlt – bitte neu laden")
    with tempfile.TemporaryDirectory() as td:
        try:
            await asyncio.to_thread(slicer.prepare, req, models, Path(td), [], True)
        except KeyError as ex:
            raise HTTPException(400, str(ex)) from ex
        data = (Path(td) / "plate.3mf").read_bytes()
    return _save_export(data, req.get("name") or "Orca-Mobile-Projekt", "3mf")


@app.post("/api/export/stl")
def export_stl(body: dict = Body(...)):
    """Teile so, wie sie auf der Platte liegen, als eine STL-Datei."""
    vs, fs, base = [], [], 0
    for o in body.get("objects") or []:
        m = models.get(o["id"])
        if not m:
            continue
        w = _world(m, o["matrix"])
        vs.append(w.vertices)
        fs.append(w.faces + base)
        base += len(w.vertices)
    if not vs:
        raise HTTPException(400, "Keine Teile")
    merged = meshes.Mesh(body.get("name") or "Platte", np.vstack(vs), np.vstack(fs))
    return _save_export(merged.to_stl(), body.get("name") or "Orca-Mobile", "stl")


def _project_model_ids() -> set[str]:
    ids = set()
    for f in PROJECTS.glob("*.json"):
        try:
            ids |= {o.get("id") for o in json.loads(f.read_text(encoding="utf-8")).get("state", {}).get("plate", [])}
        except (OSError, ValueError):
            pass
    return ids


@app.get("/api/projects")
def projects_list():
    out = []
    for f in sorted(PROJECTS.glob("*.json"), key=lambda p: -p.stat().st_mtime):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        st = d.get("state", {})
        out.append({"id": f.stem, "name": d.get("name"), "saved": d.get("saved"), "parts": len(st.get("plate") or []),
                    "plates": st.get("plates", 1), "machine": st.get("machine")})
    return out


@app.post("/api/projects")
def projects_save(body: dict = Body(...)):
    import time as _time
    name = (body.get("name") or "").strip()[:80] or "Projekt"
    st = load_state()
    pid = re.sub(r"[^a-z0-9-]", "", str(body.get("id") or "")) or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or uuid.uuid4().hex[:8]
    (PROJECTS / f"{pid}.json").write_text(json.dumps({"name": name, "saved": _time.time(),
                                                       "state": {k: st.get(k) for k in PROJECT_KEYS}}, ensure_ascii=False), encoding="utf-8")
    return {"id": pid, "name": name}


@app.post("/api/projects/{pid}/open")
def projects_open(pid: str):
    f = PROJECTS / f"{re.sub(r'[^a-z0-9-]', '', pid)}.json"
    if not f.exists():
        raise HTTPException(404, "Projekt nicht gefunden")
    snap = json.loads(f.read_text(encoding="utf-8")).get("state", {})
    st = load_state()
    st.update({k: v for k, v in snap.items() if k != "active_printer" and v is not None})
    st["plate"] = [o for o in st.get("plate") or [] if o.get("id") in models]  # gelöschte Modelle überspringen
    save_state(st)
    return public_state(st)


@app.delete("/api/projects/{pid}")
def projects_delete(pid: str):
    (PROJECTS / f"{re.sub(r'[^a-z0-9-]', '', pid)}.json").unlink(missing_ok=True)
    return {"ok": True}


def _state_for_cleanup() -> dict:
    st = load_state()
    st["plate"] = list(st.get("plate") or []) + [{"id": i} for i in _project_model_ids()]
    return st


# ---------------------------------------------------------------- Speicher
@app.get("/api/storage")
def storage():
    return storage_info(DATA, slicer, MODELS) | {"keep_days": keep_days()}


@app.post("/api/storage/cleanup")
def storage_cleanup(body: dict = Body(default={})):
    r = cleanup(slicer, queue, models, _state_for_cleanup(), keep_days(), everything=bool(body.get("all")))
    return r | {"storage": storage_info(DATA, slicer, MODELS)}


# ---------------------------------------------------------------- Slicen
@app.post("/api/slice")
async def slice_plate(req: dict = Body(...)):
    if not req.get("objects"):
        raise HTTPException(400, "Keine Objekte auf der Platte")
    for o in req["objects"]:
        if o["id"] not in models:
            raise HTTPException(400, f"Modell {o['id']} fehlt – bitte neu laden")
    for k in ("machine", "process", "filament"):
        if not req.get(k):
            raise HTTPException(400, f"Kein {k}-Profil gewählt")
    return slicer.start(req, models).to_dict()


@app.get("/api/jobs")
def jobs():
    return slicer.list()


def _job(jid):
    j = slicer.jobs.get(jid)
    if not j:
        raise HTTPException(404, "Job nicht gefunden")
    return j


@app.get("/api/jobs/{jid}")
def job(jid: str):
    return _job(jid).to_dict()


def _queued_jobs() -> set[str]:
    return {i["job"] for i in queue.items if i.get("status") in ("wartet", "startet", "druckt")}


@app.delete("/api/jobs/{jid}")
def delete_job(jid: str):
    j = _job(jid)
    if jid in _queued_jobs():
        raise HTTPException(400, "Dieser Auftrag steht noch in der Warteschlange – dort zuerst entfernen.")
    if j.status in ("wartend", "slicen"):
        raise HTTPException(400, "Dieser Auftrag wird gerade gesliced.")
    slicer.delete(jid)
    return {"ok": True}


@app.patch("/api/jobs/{jid}")
def rename_job(jid: str, body: dict = Body(...)):
    """Slice umbenennen – der Name wird zum Dateinamen am Drucker."""
    j = _job(jid)
    name = re.sub(r"\s+", " ", str(body.get("name") or "")).strip()
    if not name:
        raise HTTPException(400, "Bitte einen Namen eingeben")
    if len(name) > 80:
        raise HTTPException(400, "Name zu lang (max. 80 Zeichen)")
    j.name = name
    j.save()
    return {**j.to_dict(), "file": _gcode_name(j)}


@app.post("/api/jobs/delete")
def delete_jobs(body: dict = Body(default={})):
    """Mehrere oder alle Slices löschen – Aufträge in der Warteschlange und laufende Slices bleiben erhalten."""
    keep = _queued_jobs()
    ids = list(slicer.jobs) if body.get("all") else list(body.get("ids") or [])
    deleted = skipped = 0
    for jid in ids:
        j = slicer.jobs.get(jid)
        if not j:
            continue
        if jid in keep or j.status in ("wartend", "slicen"):
            skipped += 1
            continue
        slicer.delete(jid)
        deleted += 1
    from .housekeeping import release_memory
    release_memory()
    return {"deleted": deleted, "skipped": skipped}


@app.delete("/api/stats/history")
def clear_history():
    """Druck-Verlauf und Verbrauchsstatistik leeren (laufende Drucke bleiben eingetragen)."""
    queue.history = [h for h in queue.history if h.get("result") == "druckt"]
    queue._save()
    return queue.stats()


@app.get("/api/jobs/{jid}/gcode")
def job_gcode(jid: str):
    j = _job(jid)
    return FileResponse(j.folder / "result.gcode", filename=_gcode_name(j), media_type="text/plain")


@app.get("/api/jobs/{jid}/preview")
def job_preview(jid: str):
    return FileResponse(_job(jid).folder / "preview.bin", media_type="application/octet-stream")


def _gcode_name(j) -> str:
    return f"{safe_filename(j.name)}.gcode"


def _job_for_file(filename: str | None):
    """Auftrag zur Datei, die der Drucker gerade druckt (neuester passender, bevorzugt zuletzt gestartet)."""
    base = str(filename or "").split("/")[-1]
    if not base:
        return None
    started = [h.get("job") for h in reversed(queue.history) if f"{safe_filename(h.get('name') or '')}.gcode" == base]
    for jid in started:
        j = slicer.jobs.get(jid)
        if j and j.status == "fertig":
            return j
    hits = [j for j in slicer.jobs.values() if j.status == "fertig" and _gcode_name(j) == base]
    return max(hits, key=lambda j: j.created) if hits else None


@app.get("/api/jobs/{jid}/thumb")
async def job_thumb(jid: str):
    """Kleines Bild des gesliceten Objekts (wird beim ersten Abruf gezeichnet und gemerkt)."""
    j = _job(jid)
    png = j.folder / "thumb.png"
    if not png.exists():
        if not (j.folder / "preview.bin").exists():
            raise HTTPException(404, "Keine Vorschau")
        cols = [f.get("color") for f in (j.result or {}).get("filaments") or []]
        try:
            await asyncio.to_thread(gcode.thumbnail, j.folder / "preview.bin", png, cols or None)
        except Exception as ex:  # noqa: BLE001
            raise HTTPException(404, f"Kein Bild: {ex}") from ex
    return FileResponse(png, media_type="image/png", headers={"Cache-Control": "max-age=86400"})


@app.get("/api/printer/job")
def printer_job():
    """Welcher Orca-Auftrag läuft gerade auf dem aktiven Drucker? (für das Vorschaubild)"""
    fn = printer.summary().get("filename")
    # Zuletzt von Orca auf diesem Drucker gestarteter Auftrag (direkt oder aus der Warteschlange)
    last, age = None, 1e9
    for h in reversed(queue.history):
        if h.get("printer") == queue.pid():
            c = slicer.jobs.get(h.get("job"))
            if h.get("result") == "druckt" and c and c.status == "fertig":
                last, age = c, time.time() - (h.get("started") or 0)
            break
    # Frisch gestartet: der Drucker meldet beim Aufheizen/Nivellieren oft noch keinen oder den alten
    # Dateinamen → in den ersten Minuten gilt der gerade gestartete Auftrag.
    j = last if last and age < 300 else _job_for_file(fn)
    if not j and not fn and last and age < 1800:
        j = last
    return {"job": j.id if j else None, "name": j.name if j else None}


# ---------------------------------------------------------------- Drucker
@app.get("/api/printer/discover")
async def printer_discover():
    return await sdcp.discover()


@app.get("/api/printer/status")
def printer_status():
    d = printer.summary()
    d["upload"] = upload_progress
    return d


@app.post("/api/printer/send/{jid}")
async def printer_send(jid: str, body: dict = Body(default={})):
    j = _job(jid)
    if j.status != "fertig":
        raise HTTPException(400, "Job ist noch nicht fertig gesliced")
    if printer.kind == "none" or not printer.ip:
        raise HTTPException(400, "Kein Drucker eingerichtet – unter „Gerät“ einrichten oder G-Code herunterladen")
    name = _gcode_name(j)
    upload_progress.clear()
    upload_progress.update({"job": jid, "file": name, "progress": 0.0, "state": "lädt hoch"})
    try:
        await printer.upload(j.folder / "result.gcode", name, lambda p: upload_progress.update(progress=p))
        upload_progress["state"] = "hochgeladen"
        if body.get("start", True):
            if not body.get("plate_checked"):
                raise RuntimeError("Bitte zuerst bestätigen, dass die Druckplatte leer ist.")
            st = load_state()
            await printer.start_print(name, body.get("leveling", st["leveling"]), body.get("timelapse", st["timelapse"]))
            queue.log_start(j, "direkt", printer.active)
            upload_progress["state"] = "Druck gestartet"
    except Exception as ex:  # noqa: BLE001
        upload_progress["state"] = f"Fehler: {ex}"
        raise HTTPException(502, str(ex)) from ex
    return {"ok": True, "file": name}


@app.post("/api/printer/action/{action}")
async def printer_action(action: str, body: dict = Body(default={})):
    try:
        return await printer.action(action, body)
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, str(ex)) from ex


# ---------------------------------------------------------------- Einrichtung (Hersteller, Drucker, Anbindung)
@app.get("/api/setup/vendors")
def setup_vendors():
    return {"vendors": store.available_vendors(), "selected": store.vendors}


@app.get("/api/setup/printers/{vendor}")
def setup_printers(vendor: str):
    try:
        return store.vendor_printers(vendor)
    except KeyError as ex:
        raise HTTPException(404, str(ex)) from ex


@app.get("/api/printer/types")
def printer_types():
    return PRINTER_TYPES


@app.post("/api/printer/test")
async def printer_test(body: dict = Body(...)):
    """Verbindung prüfen, ohne die aktuelle Einstellung zu ändern."""
    cls = PRINTER_CLASSES.get(body.get("type"))
    if not cls or body.get("type") == "none":
        return {"ok": True, "text": "Kein Drucker – nur slicen."}
    if body.get("type") == "sdcp":
        found = await sdcp.discover(1.5)
        hit = next((f for f in found if f.get("ip") == body.get("host")), None)
        return {"ok": bool(hit), "text": f"Gefunden: {hit.get('name')}" if hit else "Drucker nicht gefunden (Suche per Broadcast). Speichern geht trotzdem – die Verbindung wird dann direkt aufgebaut."}
    dev = cls.__new__(cls)
    dev.cfg, dev.ip, dev.data, dev.code, dev._task = body, body.get("host"), {}, 0, None
    try:
        await dev.poll()
        from .printers import STATE_TEXT
        return {"ok": True, "text": f"Verbunden ✔ – {dev.data.get('name') or 'Drucker'}: {STATE_TEXT.get(dev.code, dev.code)}"}
    except Exception as ex:  # noqa: BLE001
        return {"ok": False, "text": f"Keine Verbindung: {ex}"}


@app.get("/api/printer/filaments")
async def printer_filaments():
    """Im Drucker eingelegte Filamente (Klipper/Moonraker: Snapmaker U1, Happy Hare, AFC, Spoolman)."""
    dev = printer.get()
    if not getattr(dev, "caps", {}).get("filaments"):
        raise HTTPException(400, "Dieser Drucker meldet keine eingelegten Filamente.")
    try:
        return await dev.filaments()
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, f"Drucker hat nicht geantwortet: {ex}") from ex


@app.get("/api/printer/details")
async def printer_details():
    """Alle Infos, die der aktive Drucker über seine Schnittstelle liefert (Abschnitte + Rohdaten)."""
    dev = printer.dev
    if not hasattr(dev, "details"):
        return {"sections": [], "raw": {}}
    try:
        return await dev.details()
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, str(ex)) from ex


def _dev_host(dev) -> str:
    from urllib.parse import urlparse
    return urlparse(dev.url).hostname if getattr(dev, "url", None) else str(dev.ip)


@app.get("/api/printer/history")
async def printer_history():
    """Druckverlauf direkt vom Drucker (Elegoo), mit Ergebnis, Fehlergrund und Zeitraffer."""
    dev = printer.dev
    if not hasattr(dev, "history"):
        return []
    try:
        items = await dev.history()
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, str(ex)) from ex
    return [{k: v for k, v in i.items() if k not in ("video_url", "thumb_url")} for i in items]


async def _printer_file_url(task: str, key: str) -> str:
    dev = printer.dev
    if not hasattr(dev, "history"):
        raise HTTPException(404, "Kein Verlauf bei diesem Drucker")
    hit = next((i for i in await dev.history(50) if i.get("id") == task), None)
    url = (hit or {}).get(key) or ""
    if not url:
        raise HTTPException(404, "Nicht vorhanden")
    host = _dev_host(dev)
    if url.startswith(host):
        url = f"http://{url}"
    elif url.startswith("/"):
        url = f"http://{host}{url}"
    elif not url.startswith("http"):
        url = f"http://{host}/{url}"
    # nur vom Drucker selbst laden (keine fremden Adressen)
    from urllib.parse import urlparse
    if urlparse(url).hostname != host:
        raise HTTPException(400, "Adresse gehört nicht zum Drucker")
    return url


@app.get("/api/printer/history/{task}/thumb")
async def printer_history_thumb(task: str):
    url = await _printer_file_url(task, "thumb_url")
    dev = printer.dev
    async with (dev.client(15) if hasattr(dev, "client") else httpx.AsyncClient(timeout=15)) as c:
        r = await c.get(url)
    if r.status_code != 200:
        raise HTTPException(502, "Bild nicht erreichbar")
    return Response(r.content, media_type=r.headers.get("content-type", "image/png"), headers={"Cache-Control": "max-age=86400"})


@app.get("/api/printer/history/{task}/video")
async def printer_history_video(task: str):
    """Zeitraffer-Video vom Drucker durchreichen (zum Ansehen oder Speichern)."""
    url = await _printer_file_url(task, "video_url")
    client = httpx.AsyncClient(timeout=httpx.Timeout(60, connect=8))
    try:
        r = await client.send(client.build_request("GET", url), stream=True)
    except Exception as ex:  # noqa: BLE001
        await client.aclose()
        raise HTTPException(502, f"Video nicht erreichbar: {ex}") from ex

    async def gen():
        try:
            async for chunk in r.aiter_raw():
                yield chunk
        finally:
            await r.aclose()
            await client.aclose()

    headers = {"Content-Disposition": f'inline; filename="zeitraffer-{task[:8]}.mp4"'}
    if r.headers.get("content-length"):
        headers["Content-Length"] = r.headers["content-length"]
    return StreamingResponse(gen(), media_type=r.headers.get("content-type", "video/mp4"), headers=headers)


@app.get("/api/printer/files")
async def printer_files():
    try:
        return await printer.files()
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, str(ex)) from ex


@app.post("/api/printer/files/print")
async def printer_file_print(body: dict = Body(...)):
    st = load_state()
    name = body["name"].split("/")[-1]
    if not body.get("plate_checked"):
        raise HTTPException(400, "Bitte zuerst bestätigen, dass die Druckplatte leer ist.")
    try:
        await printer.start_print(name, body.get("leveling", st["leveling"]), body.get("timelapse", st["timelapse"]))
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, str(ex)) from ex
    return {"ok": True}


@app.post("/api/printer/files/delete")
async def printer_file_delete(body: dict = Body(...)):
    try:
        await printer.delete_files(body["names"])
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, str(ex)) from ex
    return {"ok": True}


# Offene Kamera-Weiterleitungen. Der Drucker liefert nur wenige Videoströme gleichzeitig. Verschwindet ein Browser
# ohne Abmelden (z. B. WLAN-Wechsel, Handy schläft), hielt sein alter Strom den Platz bis zum Neustart besetzt.
# Darum gilt: der neueste Zuschauer gewinnt, ältere Ströme werden beendet.
_cam_streams: list[tuple] = []
CAM_MAX = 1


async def _cam_close(h):
    if h in _cam_streams:
        _cam_streams.remove(h)
    r, client = h
    try:
        await r.aclose()
    finally:
        await client.aclose()


@app.get("/api/printer/camera")
async def printer_camera():
    try:
        url = await printer.video_url()
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, str(ex)) from ex
    while len(_cam_streams) >= CAM_MAX:
        await _cam_close(_cam_streams[0])
    # kein Bild für 20 s → Strom beenden (statt ewig auf einer toten Verbindung zu hängen)
    client = httpx.AsyncClient(timeout=httpx.Timeout(20, connect=8))
    req = client.build_request("GET", url)
    try:
        r = await client.send(req, stream=True)
    except Exception as ex:  # noqa: BLE001
        await client.aclose()
        raise HTTPException(502, f"Kamera nicht erreichbar: {ex}") from ex
    h = (r, client)
    _cam_streams.append(h)

    async def gen():
        try:
            async for chunk in r.aiter_raw():
                yield chunk
        except Exception:  # noqa: BLE001 – Strom wurde beendet (neuer Zuschauer, Zeitüberschreitung)
            pass
        finally:
            await _cam_close(h)

    return StreamingResponse(gen(), media_type=r.headers.get("content-type", "multipart/x-mixed-replace"),
                             headers={"Cache-Control": "no-store"})


@app.post("/api/printer/reconnect")
async def printer_reconnect():
    """Von der Weboberfläche nach Netzwechsel/Aufwachen: hängt die Verbindung zum Drucker, neu verbinden."""
    dev = printer.dev
    if hasattr(dev, "reconnect") and not (dev.connected and time.time() - getattr(dev, "_last_rx", 0) < 15):
        dev.reconnect()
    return {"ok": True}


# ---------------------------------------------------------------- Warteschlange (nie Autostart)
async def _upload_and_start(jid: str, pid: str | None = None):
    dev = printer.get(pid)
    j = _job(jid)
    name = _gcode_name(j)
    upload_progress.clear()
    upload_progress.update({"job": jid, "file": name, "progress": 0.0, "state": "lädt hoch"})
    await dev.upload(j.folder / "result.gcode", name, lambda p: upload_progress.update(progress=p))
    st = load_state()
    await dev.start_print(name, st["leveling"], st["timelapse"])
    upload_progress["state"] = "Druck gestartet"
    queue.log_start(j, "warteschlange", pid)


@app.get("/api/queue")
def queue_state():
    return queue.state() | {"printer_idle": queue.printer_idle()}


@app.post("/api/queue")
def queue_add(body: dict = Body(...)):
    try:
        queue.add(body["jobs"], body.get("printer"))
    except ValueError as ex:
        raise HTTPException(400, str(ex)) from ex
    return queue.state()


@app.delete("/api/queue/{qid}")
def queue_remove(qid: str):
    queue.remove(qid)
    return queue.state()


@app.post("/api/queue/{qid}/move")
def queue_move(qid: str, body: dict = Body(...)):
    queue.move(qid, int(body.get("delta", 0)))
    return queue.state()


@app.post("/api/queue/confirm")
async def queue_confirm(body: dict = Body(...)):
    try:
        res = await queue.confirm_and_start(_upload_and_start, bool(body.get("plate_checked")), body.get("printer"))
    except (ValueError, RuntimeError) as ex:
        raise HTTPException(400, str(ex)) from ex
    return queue.state() | res


@app.get("/api/printer/snapshot")
async def printer_snapshot():
    try:
        jpg = await queue.snapshot()
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, f"Kamerabild nicht verfügbar: {ex}") from ex
    return Response(jpg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/api/printer/plate-check")
async def printer_plate_check():
    try:
        jpg = await queue.snapshot()
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, f"Kamerabild nicht verfügbar: {ex}") from ex
    return queue.compare(jpg) or {"similarity": None, "looks_empty": None}


@app.post("/api/printer/reference")
async def printer_reference():
    try:
        queue.save_reference(await queue.snapshot())
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, f"Kamerabild nicht verfügbar: {ex}") from ex
    return {"ok": True}


@app.get("/api/stats")
def stats():
    return queue.stats()


# ---------------------------------------------------------------- Kalibrierung
@app.post("/api/calib/{kind}")
async def calib_start(kind: str, body: dict = Body(...)):
    try:
        fil = store.resolve("filament", body["filament"])
        plan = calib.plan(kind, fil, body.get("params"))
    except (KeyError, ValueError) as ex:
        raise HTTPException(400, str(ex)) from ex
    objs = []
    # Testobjekte als Gruppe mittig auf die Platte
    ext = [(o["x"], o["y"], o["x"] + float(o["mesh"].bbox[1][0] - o["mesh"].bbox[0][0]),
            o["y"] + float(o["mesh"].bbox[1][1] - o["mesh"].bbox[0][1])) for o in plan["objects"]]
    ox = 128 - (min(e[0] for e in ext) + max(e[2] for e in ext)) / 2
    oy = 128 - (min(e[1] for e in ext) + max(e[3] for e in ext)) / 2
    for o in plan["objects"]:
        m = o["mesh"]
        mn = m.bbox[0]
        cid = "calib_" + uuid.uuid4().hex[:8]
        models[cid] = m
        x, y = ox + o["x"] - float(mn[0]), oy + o["y"] - float(mn[1])
        objs.append({"id": cid, "matrix": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, -float(mn[2]), 1]})
    req = {"objects": objs, "machine": body["machine"], "process": body["process"], "filament": body["filament"],
           "filaments": [{"name": body["filament"]}], "bed_type": body.get("bed_type"),
           "name": f"Kalibrierung {dict(temp='Temperatur', flow='Fluss', pa='Pressure Advance', retract='Rückzug', maxflow='Max. Volumenstrom')[kind]}",
           "overrides": {"process": plan["process"], "machine": plan.get("machine", {})},
           "calib": plan["post"]}
    job = slicer.start(req, models)
    return {"job": job.to_dict(), "legend": plan["legend"], "ask": plan["ask"], "apply": plan["apply"], "kind": kind}


@app.post("/api/calib-apply")
def calib_apply(body: dict = Body(...)):
    """Übernimmt einen Kalibrierwert ins Filamentprofil (Systemprofil -> eigenes Profil „… (kalibriert)“)."""
    name, key, value = body["filament"], body["key"], body["value"]
    det = store.detail("filament", name)
    target = name if not det["system"] else f"{name} (kalibriert)"
    inherits = det["inherits"] if not det["system"] else name
    try:
        cur = store.detail("filament", target)["values"] if target != name else det["values"]
    except KeyError:
        cur = det["values"]
    vals = dict(cur)
    vals[key] = [str(value)]
    if key == "pressure_advance":
        vals["enable_pressure_advance"] = ["1"]
    store.save_user("filament", target, inherits, vals, load_state().get("machine"))
    return {"name": target}


# ---------------------------------------------------------------- Oberfläche
@app.middleware("http")
async def static_no_cache(request, call_next):
    """Oberfläche (JS/CSS/HTML) nie ungeprüft aus dem Handy-Cache nehmen. Ohne diese Angabe hielt die
    Android-WebView nach einem Add-on-Update tagelang die alte Oberfläche fest. Mit ETag kostet die
    Prüfung kaum etwas (304, wenn unverändert)."""
    resp = await call_next(request)
    if request.method == "GET" and not request.url.path.startswith("/api/") and "cache-control" not in resp.headers:
        resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.get("/")
def index():
    return FileResponse(APP_DIR / "static/index.html", headers={"Cache-Control": "no-cache"})


app.mount("/", StaticFiles(directory=APP_DIR / "static"), name="static")


@app.exception_handler(Exception)
async def all_errors(_req, ex):
    return _error_response(ex)
