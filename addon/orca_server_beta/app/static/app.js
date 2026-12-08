// Orca Mobile – Hauptlogik: Navigation, Profilauswahl, Slicen
import { $, $$, api, enc, S, on, emit, saveState, toast, dialog } from './core.js';
import * as plate from './plate.js';
import * as preview from './preview.js';
import * as device from './device.js';
import * as settings from './settings.js';
import * as jobs from './jobs.js';
import * as psetup from './printersetup.js';
import { renderHelp } from './help.js';
import { matchPreset } from './filmatch.js';
import { bindOrcaProfiles, orcaProfilesAction } from './orcaprofiles.js';
import { initCad, openCad, editInCad, refreshCad } from './cadlink.js';
import { openNas, nasAction } from './nas.js';

// für automatische Tests (Belastungstest der Oberfläche)
window.__om = { plate, S };

async function boot() {
  try {
    [S.meta, S.state] = await Promise.all([api('meta'), api('state')]);
  } catch (e) {
    document.body.innerHTML = `<div class="sheet"><b>Server nicht erreichbar</b><p class="note err">${e.message}</p></div>`;
    return;
  }
  plate.initPlate();
  preview.initPreview();
  settings.initSettings();
  device.initDevice();
  jobs.initJobs();
  bindUi();
  bindQuick();
  bindShapes();
  bindOrcaProfiles();
  bindSliceName();
  fillBedTypes();
  await loadPresets(true);
  renderQuick();
  renderSlots();
  await plate.restorePlate(S.state.plate, S.state.plates, S.state.plate_active);
  plate.showPlate();
  $('#opt-leveling').checked = !!S.state.leveling;
  $('#opt-timelapse').checked = !!S.state.timelapse;
  preview.refreshJobs().catch(() => {});
  handleSharedFiles();
  initCad();
  if (!S.state.setup_done) psetup.startWizard(null, true);
}

// ---------------------------------------------------------------- Navigation
function showView(name) {
  $$('.view').forEach(v => v.classList.toggle('active', v.id === 'view-' + name));
  $$('#bottomnav button').forEach(b => b.classList.toggle('on', b.dataset.view === name));
  if (name === 'settings') settings.openSettings();
  if (name === 'device') device.loadFiles();
  if (name === 'jobs') { jobs.refreshQueue(); jobs.loadStats(); }
  window.dispatchEvent(new Event('resize'));
}

// Android-App aktualisiert sich über das Add-on: neue Version melden, mit einem Tipp installieren
async function checkAppUpdate() {
  const A = window.OrcaApp;
  let latest;
  try { latest = await api('app/latest'); } catch (_) { return; }
  const mine = A.versionCode ? A.versionCode() : 0;
  if (!latest.code || (mine && latest.code <= mine)) return;
  const key = 'om_app_update_asked';
  if (localStorage.getItem(key) === String(latest.code)) return;  // pro Version nur einmal fragen
  localStorage.setItem(key, String(latest.code));
  if (A.installUpdate) {
    if (await dialog(`Neue Version der Orca-Mobile-App verfügbar (${latest.name}). Jetzt laden? Danach oben auf die Benachrichtigung tippen und installieren.`, { okText: '⬇ Laden' }))
      A.installUpdate(new URL('api/app/apk', location.href).href);
  } else if (await dialog('Neue Orca-Mobile-App verfügbar. Diese Version muss ein letztes Mal von Hand installiert werden – danach aktualisiert sich die App selbst.', { okText: 'Herunterladen' })) {
    location.href = 'https://github.com/bastiglaser/orca-mobile/releases/tag/android-latest';
  }
}

function bindUi() {
  $$('#bottomnav button').forEach(b => b.addEventListener('click', () => showView(b.dataset.view)));
  if (window.OrcaApp) { // in der Android-App: Tippen aufs Logo = Server-Einstellungen
    $('.brand').title = 'Server-Adresse ändern';
    $('.brand').addEventListener('click', () => window.OrcaApp.openSetup());
    // Über HA/Nabu Casa läuft die Oberfläche unter einer Ingress-Adresse: der App sagen, wohin sie
    // geteilte Dateien hochladen soll
    if (window.OrcaApp.setBase) window.OrcaApp.setBase(location.origin + location.pathname.replace(/[^/]*$/, ''));
    checkAppUpdate();
  }
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-act]');
    if (!b) return;
    const a = b.dataset.act;
    if (a === 'add') { $('#modal-add').classList.remove('hidden'); refreshCad(); }
    else if (a === 'add-close') $('#modal-add').classList.add('hidden');
    else if (a === 'add-file') { $('#modal-add').classList.add('hidden'); $('#file-input').click(); }
    else if (a === 'arrange') plate.arrange();
    else if (a === 'view-top') plate.setView('top');
    else if (a === 'view-iso') plate.setView('iso');
    else if (a === 'deselect') plate.select(null);
    else if (['rot-z', 'lay-flat', 'dup', 'del', 'cut', 'orient', 'mirror-x', 'mirror-y', 'mirror-z', 'scale-reset', 'split', 'boolean', 'simplify', 'repair'].includes(a)) plate.objectAction(a);
    else if (a === 'cad') { $('#modal-add').classList.add('hidden'); openCad(); }
    else if (a === 'cad-edit') editInCad();
    else if (a === 'nas') { $('#modal-add').classList.add('hidden'); openNas(); }
    else if (a.startsWith('nas-')) nasAction(a, b);
    else if (a === 'shapes') { $('#modal-add').classList.add('hidden'); $('#modal-shapes').classList.remove('hidden'); }
    else if (a === 'shapes-close') $('#modal-shapes').classList.add('hidden');
    else if (a === 'projects') { $('#modal-add').classList.add('hidden'); openProjects(); }
    else if (a === 'projects-close') $('#modal-projects').classList.add('hidden');
    else if (a === 'proj-save') saveProject();
    else if (a === 'exp-3mf' || a === 'exp-stl') exportPlate(a === 'exp-3mf' ? '3mf' : 'stl');
    else if (a === 'range-add') plate.addRange();
    else if (a === 'mod-add') plate.addModifier();
    else if (a === 'shapes-add') addShape();
    else if (a === 'orient-all') plate.orientAll();
    else if (a === 'paint') { if ((S.state.slots || []).length < 2) toast('Tipp: Unter „Filamente“ weitere Filamente anlegen, um mehrere Farben zu malen.'); plate.startPaint(); }
    else if (a === 'paint-done') plate.stopPaint(true);
    else if (a === 'paint-cancel') plate.stopPaint(false);
    else if (a === 'paint-sub') plate.subdividePaintObj();
    else if (a === 'slice') slice();
    else if (a === 'slice-all') sliceAll();
    else if (a === 'slot-add') addSlot();
    else if (a === 'slot-printer') slotsFromPrinter();
    else if (a === 'calib') jobs.openCalib();
    else if (a === 'help') {
      renderHelp(async (t, keys, title) => { $('#modal-help').classList.add('hidden'); const p = settings.focusKeys(t, keys, title); showView('settings'); await p; },
        () => { $('#modal-help').classList.add('hidden'); jobs.openCalib(); });
      $('#modal-help').classList.remove('hidden');
    }
    else if (a === 'help-close') $('#modal-help').classList.add('hidden');
    else if (a === 'oprof' || a.startsWith('oprof-') || a.startsWith('cl-')) orcaProfilesAction(a, b);
    else if (a.startsWith('cal-')) jobs.calibAction(a);
    else if (a.startsWith('mc-') || a.startsWith('q-') || a.startsWith('sto-') || a.startsWith('sl-') || a.startsWith('st-')) jobs.jobsAction(a);
    else if (a === 'pv-del') deleteCurrentJob();
    else if (a === 'pv-ren' && S.currentJob) {
      jobs.renameJob(S.currentJob, $('#pv-name').textContent).then(ok => ok && preview.refreshJobs(S.currentJob));
    }
    else if (a === 'to-queue') preview.queueCurrent();
    else if (a === 'edit-process') { showView('settings'); settings.openSettings('process'); }
    else if (a === 'edit-filament') { showView('settings'); settings.openSettings('filament'); }
    else if (a === 'pv-top') preview.view('top');
    else if (a === 'pv-iso') preview.view('iso');
    else if (a === 'print') preview.sendToPrinter(true);
    else if (a === 'upload-only') preview.sendToPrinter(false);
    else if (a === 'pr-switch') psetup.openSwitcher();
    else if (a === 'pr-add') psetup.startWizard();
    else if (a === 'pr-edit') { const p = psetup.activePrinter(); if (!p) psetup.startWizard(); else if (p.source === 'ha') toast('Dieser Drucker wird in der HA-Konfiguration des Add-ons verwaltet.', true); else psetup.startWizard(p); }
    else if (a.startsWith('dev-') || a.startsWith('dm-') || a === 'cam' || a === 'cam-full') device.deviceAction(a);
    else if (a.startsWith('set-')) settings.settingsAction(a);
  });
  $('#p-size').addEventListener('input', e => plate.setPaintSize(+e.target.value));
  $('#p-pressure').addEventListener('change', e => plate.setPenPressure(e.target.checked));
  $('#obj-vlh').addEventListener('change', e => plate.setVariableLayer(e.target.value));
  $('#file-input').addEventListener('change', async e => {
    await plate.uploadFiles([...e.target.files]);
    e.target.value = '';
  });
  $('#sel-machine').addEventListener('change', e => selectPreset('machine', e.target.value));
  $('#sel-process').addEventListener('change', e => selectPreset('process', e.target.value));
  $('#sel-filament').addEventListener('change', e => selectPreset('filament', e.target.value));
  $('#sel-bed').addEventListener('change', e => saveState({ bed_type: e.target.value }));
  on('select-preset', async ({ type, name, reload, stay }) => {
    if (reload) await loadPresets(false);
    await selectPreset(type, name);
    if (!stay) settings.openSettings(type);
  });
  on('show-job', async id => { await preview.refreshJobs(id); showView('preview'); });
  on('jobs-changed', () => preview.refreshJobs().catch(() => {}));
  $('#flush-factor').addEventListener('change', e => saveState({ flush_factor: parseFloat(e.target.value) }));
  on('edits-changed', () => { updateDirtyNote(); updateClearance(); });
  on('save-state', p => saveState(p));
}

function fillBedTypes() {
  const m = S.meta.options.curr_bed_type;
  $('#sel-bed').innerHTML = m.enum_values.map((v, i) => `<option value="${v}">${m.enum_labels_de[i] || v}</option>`).join('');
  $('#sel-bed').value = S.state.bed_type;
}

// ---------------------------------------------------------------- Profile
function fillSelect(sel, list, value) {
  const usr = list.filter(p => !p.system), sys = list.filter(p => p.system);
  sel.innerHTML = (usr.length ? `<optgroup label="Eigene">${usr.map(p => `<option>${p.name}</option>`).join('')}</optgroup>` : '') +
    `<optgroup label="System">${sys.map(p => `<option>${p.name}</option>`).join('')}</optgroup>`;
  sel.value = value;
}

async function loadPresets(first) {
  S.presets.machine = await api('presets/machine');
  if (!S.presets.machine.some(p => p.name === S.state.machine)) S.state.machine = S.presets.machine[0]?.name;
  await loadDependent(first);
}

async function loadDependent() {
  const mach = S.state.machine;
  const md = await api(`presets/machine/${enc(mach)}`);
  S.machineValues = md.values;
  plate.setMachine({ ...md.values, ...S.edits.machine });
  S.presets.process = await api(`presets/process?machine=${enc(mach)}`);
  S.presets.filament = await api(`presets/filament?machine=${enc(mach)}`);
  const patch = {};
  if (!S.presets.process.some(p => p.name === S.state.process))
    patch.process = S.presets.process.find(p => p.name === md.values.default_print_profile)?.name || S.presets.process[0]?.name || '';
  if (!S.presets.filament.some(p => p.name === S.state.filament)) {
    const df = [].concat(md.values.default_filament_profile || [])[0];
    patch.filament = S.presets.filament.find(p => p.name === df)?.name || S.presets.filament[0]?.name || '';
  }
  if (Object.keys(patch).length) await saveState(patch);
  fillSelect($('#sel-machine'), S.presets.machine, S.state.machine);
  fillSelect($('#sel-process'), S.presets.process, S.state.process);
  fillSelect($('#sel-filament'), S.presets.filament, S.state.filament);
  updateDirtyNote();
  updateClearance();
  if ($('#quick-note')) renderQuick();
  if ($('#slots')) renderSlots();
}

// ---------------------------------------------------------------- Filament-Slots (Canvas: bis 4 Farben)
const DEFAULT_COLORS = ['#00a896', '#f0a020', '#e8e8e8', '#202020'];

function slots() {
  const sl = (S.state.slots && S.state.slots.length) ? S.state.slots.map(x => ({ ...x })) : [{ name: S.state.filament, color: DEFAULT_COLORS[0] }];
  if (sl[0].name !== S.state.filament && S.state.filament) sl[0].name = S.state.filament;
  return sl;
}

function renderSlots() {
  const sl = slots();
  const box = $('#slots');
  box.innerHTML = '';
  sl.forEach((x, i) => {
    const el = document.createElement('div');
    el.className = 'slot';
    el.innerHTML = `<span class="num">${i + 1}</span><input type="color" value="${x.color || DEFAULT_COLORS[i % 4]}"><select></select>` +
      (i > 0 ? '<button class="ghost danger">✕</button>' : '');
    const sel = el.querySelector('select');
    const usr = S.presets.filament.filter(p => !p.system), sys = S.presets.filament.filter(p => p.system);
    sel.innerHTML = (usr.length ? `<optgroup label="Eigene">${usr.map(p => `<option>${p.name}</option>`).join('')}</optgroup>` : '') +
      `<optgroup label="System">${sys.map(p => `<option>${p.name}</option>`).join('')}</optgroup>`;
    sel.value = x.name;
    sel.addEventListener('change', async () => {
      if (i === 0) return selectPreset('filament', sel.value);
      const s2 = slots(); s2[i].name = sel.value; await saveState({ slots: s2 }); renderSlots();
    });
    el.querySelector('input').addEventListener('change', async e => {
      const s2 = slots(); s2[i].color = e.target.value; await saveState({ slots: s2 }); renderSlots();
    });
    const rm = el.querySelector('button');
    if (rm) rm.addEventListener('click', async () => { const s2 = slots(); s2.splice(i, 1); await saveState({ slots: s2 }); renderSlots(); });
    box.append(el);
  });
  $('#add-slot-btn');
  document.querySelector('[data-act=slot-add]').classList.toggle('hidden', sl.length >= 4);
  const mm = /elegoo/i.test(S.state.machine || '') ? 'Canvas' : /bambu/i.test(S.state.machine || '') ? 'AMS' : /prusa/i.test(S.state.machine || '') ? 'MMU' : 'Mehrfarbig';
  $('#slots-hint').textContent = sl.length > 1 ? `· ${sl.length} Farben – ${mm}` : '';
  $('#flush-row').classList.toggle('hidden', sl.length < 2);
  $('#flush-factor').value = String(S.state.flush_factor || 1);
  plate.setSlots(sl.map(x => x.color || '#00a896'));
}

// Eingelegte Filamente vom Drucker übernehmen (Klipper: Snapmaker U1, Happy Hare, AFC, Spoolman).
// Nur auf Knopfdruck, damit nichts ungefragt umgestellt wird. Kopf k bleibt Filament k (T0 = 1 …).
async function slotsFromPrinter() {
  let r;
  try { r = await api('printer/filaments'); } catch (e) { return toast(e.message, true); }
  const got = (r.slots || []).filter(x => x.type && x.index < 4);
  if (!got.length) return toast('Der Drucker meldet keine eingelegten Filamente.', true);
  const old = slots(), names = S.presets.filament.map(p => p.name);
  const n = Math.max(...got.map(x => x.index)) + 1;
  const sl = [], miss = [], empty = [];
  for (let i = 0; i < n; i++) {
    const g = got.find(x => x.index === i);
    const keep = old[i] || { name: old[0].name, color: DEFAULT_COLORS[i % 4] };
    if (!g) { sl.push({ ...keep, color: '#808080' }); empty.push(i + 1); continue; }
    const name = matchPreset(g, names);
    if (!name) miss.push(`${i + 1}: ${[g.vendor, g.type, g.sub].filter(Boolean).join(' ')}`);
    sl.push({ name: name || keep.name, color: g.color || keep.color });
  }
  if (sl[0].name !== S.state.filament) { S.edits.filament = {}; await saveState({ filament: sl[0].name }); }
  await saveState({ slots: sl });
  fillSelect($('#sel-filament'), S.presets.filament, S.state.filament);
  updateDirtyNote();
  renderSlots();
  const lines = got.map(g => `Filament ${g.index + 1}: ${[g.vendor, g.type, g.sub].filter(Boolean).join(' ')}${g.remaining_g != null ? ` (noch ${g.remaining_g} g)` : ''}`);
  if (miss.length) lines.push(`Kein passendes Profil für ${miss.join(', ')} – bitte selbst wählen.`);
  if (empty.length) lines.push(`Kopf ${empty.join(', ')} ist leer – beim Malen nicht verwenden.`);
  dialog(`Vom Drucker übernommen (${r.source || 'Drucker'}):\n${lines.join('\n')}`);
}

async function addSlot() {
  const sl = slots();
  if (sl.length >= 4) return;
  sl.push({ name: S.state.filament, color: DEFAULT_COLORS[sl.length % 4] });
  await saveState({ slots: sl });
  renderSlots();
}

// Abstandsbereiche anzeigen, wenn im Prozess „Objekt für Objekt“ eingestellt ist
let procCache = { name: null, values: {} };
async function updateClearance() {
  try {
    const base = quickBase();
    if (procCache.name !== base && base) {
      procCache = { name: base, values: (await api(`presets/process/${enc(base)}`)).values };
    }
    const p = { ...procCache.values, ...(quickState().mode === 'profile' ? S.edits.process : {}), ...quickOverrides() };
    const m = { ...(S.machineValues || {}), ...S.edits.machine };
    const first = v => parseFloat(Array.isArray(v) ? v[0] : v);
    plate.setClearance({
      on: p.print_sequence === 'by object',
      r: first(m.extruder_clearance_radius) || 65,
      rod: first(m.extruder_clearance_height_to_rod) || 36,
      lid: first(m.extruder_clearance_height_to_lid) || 120,
      support: String(p.enable_support ?? '0'), supportType: String(p.support_type ?? ''),
    });
  } catch (_) { /* ignore */ }
}

async function selectPreset(type, name) {
  if (!name) return;
  if (type === 'filament') {
    const sl = slots();
    sl[0] = { ...sl[0], name };
    await saveState({ slots: sl });
  }
  if (S.state[type] !== name) S.edits[type] = {};
  await saveState({ [type]: name });
  if (type === 'machine') { S.edits.machine = {}; await loadDependent(); }
  else fillSelect($('#sel-' + type), S.presets[type], name);
  updateDirtyNote();
  updateClearance();
}

setInterval(() => { const b = document.getElementById('btn-slice-all'); if (b) b.classList.toggle('hidden', plate.plates.count < 2); }, 800);

function updateDirtyNote() {
  const n = ['process', 'filament', 'machine'].map(t => [t, Object.keys(S.edits[t]).length]).filter(x => x[1]);
  const names = { process: 'Prozess', filament: 'Filament', machine: 'Drucker' };
  $('#dirty-note').classList.toggle('hidden', !n.length);
  $('#dirty-note').textContent = n.length ? 'Ungespeicherte Änderungen: ' + n.map(([t, c]) => `${names[t]} (${c})`).join(', ') : '';
}

// ---------------------------------------------------------------- Schnellwahl (wie „Max. Qualität / Max. Speed“)
// Basis sind die abgestimmten Elegoo-Profile derselben Düse, darauf kommen bewährte Anpassungen.
const QUICK = {
  quality: { base: /^0\.12mm/, label: 'Max. Qualität', set: {
    wall_loops: '3', wall_sequence: 'inner-outer-inner wall', seam_position: 'aligned_back', seam_slope_type: 'external',
    reduce_crossing_wall: '1', only_one_wall_top: '1', top_surface_pattern: 'monotonic', top_shell_layers: '7',
    bottom_shell_layers: '4', outer_wall_speed: '100', sparse_infill_pattern: 'gyroid', sparse_infill_density: '15%' },
    info: '0,12 mm Schicht, 3 Wände Innen/Außen/Innen, Naht hinten + Schrägnaht, langsame Außenwand' },
  speed: { base: /^0\.28mm/, label: 'Max. Speed', set: {
    wall_loops: '2', sparse_infill_pattern: 'grid', sparse_infill_density: '10%', top_shell_layers: '3', bottom_shell_layers: '3' },
    info: '0,28 mm Schicht, 2 Wände, 10 % Gitter-Füllung' },
  strong: { base: /^0\.20mm Strength/, label: 'Stabil', set: {
    // Kubisch statt Gyroid: Gyroid braucht in Orca 2.5.3 bei großen Teilen über 10 GB Arbeitsspeicher
    wall_loops: '5', sparse_infill_pattern: 'cubic', sparse_infill_density: '40%', top_shell_layers: '6', bottom_shell_layers: '5' },
    info: '0,20 mm Schicht, 5 Wände, 40 % Kubisch' },
};
const SUPPORTS = {
  off: { enable_support: '0' },
  tree: { enable_support: '1', support_type: 'tree(auto)', support_on_build_plate_only: '0' },
  tree_plate: { enable_support: '1', support_type: 'tree(auto)', support_on_build_plate_only: '1' },
};
const BRIM = {
  off: { brim_type: 'no_brim' }, auto: { brim_type: 'auto_brim' },
  outer: { brim_type: 'outer_only', brim_width: '5' }, ears: { brim_type: 'brim_ears' },
};

function quickState() { return { mode: 'profile', supports: 'profile', brim: 'profile', ironing: false, ...(S.state.quick || {}) }; }

function quickBase() {
  const q = quickState();
  if (q.mode === 'profile' || !QUICK[q.mode]) return S.state.process;
  const hit = S.presets.process.find(p => p.system && QUICK[q.mode].base.test(p.name));
  return hit ? hit.name : S.state.process;
}

function quickOverrides() {
  const q = quickState();
  return { ...(QUICK[q.mode]?.set || {}), ...(SUPPORTS[q.supports] || {}), ...(BRIM[q.brim] || {}),
    ...(q.ironing ? { ironing_type: 'topmost' } : {}) };
}

// Kurzbeschreibung der Schnellwahl für Prozessfeld, Vorschau und Warteschlange ('' = nur Profil)
function quickLabel() {
  const q = quickState(), parts = [];
  if (q.mode !== 'profile' && QUICK[q.mode]) parts.push(QUICK[q.mode].label);
  if (q.supports !== 'profile') parts.push('Stützen: ' + ($('#quick-supports')?.querySelector(`option[value="${q.supports}"]`)?.text || q.supports));
  if (q.brim !== 'profile') parts.push('Rand: ' + ($('#quick-brim')?.querySelector(`option[value="${q.brim}"]`)?.text || q.brim));
  if (q.ironing) parts.push('Glätten');
  return parts.join(' · ');
}

function renderQuick() {
  const q = quickState();
  $$('#quick-mode button').forEach(b => b.classList.toggle('on', b.dataset.mode === q.mode));
  $('#quick-supports').value = q.supports;
  $('#quick-brim').value = q.brim;
  $('#quick-ironing').checked = !!q.ironing;
  const sp = $('#sel-process');
  sp.disabled = q.mode !== 'profile';
  sp.querySelector('option[data-quick]')?.remove();
  if (q.mode !== 'profile' && QUICK[q.mode]) {
    const o = document.createElement('option');
    o.dataset.quick = '1';
    o.textContent = `⚡ ${QUICK[q.mode].label} (${quickBase()})`;
    sp.prepend(o);
    sp.selectedIndex = 0;
  } else if (S.state.process) sp.value = S.state.process;
  const parts = [];
  if (q.mode !== 'profile') parts.push(`Basis: ${quickBase()} – ${QUICK[q.mode].info}`);
  if (q.supports !== 'profile') parts.push(`Stützen: ${$('#quick-supports').selectedOptions[0].text}`);
  if (q.brim !== 'profile') parts.push(`Rand: ${$('#quick-brim').selectedOptions[0].text}`);
  if (q.ironing) parts.push('Glätten der obersten Fläche');
  $('#quick-note').textContent = parts.length ? parts.join(' · ') : 'Es gilt dein gewähltes Prozessprofil.';
}

async function setQuick(patch) {
  await saveState({ quick: { ...quickState(), ...patch } });
  renderQuick();
  updateClearance();
}

function bindQuick() {
  $$('#quick-mode button').forEach(b => b.addEventListener('click', () => setQuick({ mode: b.dataset.mode })));
  $('#quick-supports').addEventListener('change', e => setQuick({ supports: e.target.value }));
  $('#quick-brim').addEventListener('change', e => setQuick({ brim: e.target.value }));
  $('#quick-ironing').addEventListener('change', e => setQuick({ ironing: e.target.checked }));
}

const esc = t => String(t ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

// ---------------------------------------------------------------- Name am Drucker (je Platte)
function bindSliceName() {
  const inp = $('#slice-name');
  const box = inp.closest('.slice-name');
  const mark = () => box.classList.toggle('empty', !inp.value.trim());
  const show = () => { inp.value = (S.state.plate_names || {})[plate.plates.active] || ''; mark(); };
  let t;
  inp.addEventListener('input', () => {
    mark();
    // Name sofort im Platten-Reiter oben zeigen
    const tab = document.querySelector('#plate-tabs button.on small.pname');
    if (tab) { const v = inp.value.trim(); tab.textContent = v; tab.classList.toggle('hidden', !v); }
    clearTimeout(t);
    t = setTimeout(() => saveState({ plate_names: { ...(S.state.plate_names || {}), [plate.plates.active]: inp.value.trim() } }), 400);
  });
  document.addEventListener('plate-shown', show);
  show();
}

// ---------------------------------------------------------------- Slicen
async function slice(plateIdx = plate.plates.active, quiet = false) {
  const objs = plate.plateForSlicing(plateIdx);
  if (!objs.length) return toast(plate.objects.length ? 'Kein Teil liegt ganz auf der Platte' : 'Erst ein Modell hinzufügen', true);
  const outside = plate.objects.length - objs.length;
  if (outside) toast(`${outside} Teil(e) neben der Platte werden nicht gesliced`);
  const btn = $('#btn-slice'), st = $('#slice-status');
  btn.disabled = true;
  const btnLabel = btn.innerHTML;
  st.className = 'note';
  st.textContent = 'Slice läuft auf dem Server …';
  try {
    const send = body => api('slice', { method: 'POST', json: body });
    const body = {
      objects: objs, machine: S.state.machine, process: quickBase(), filament: S.state.filament,
      filaments: slots(), flush_factor: S.state.flush_factor || 1, plate: plateIdx, quick: quickLabel(),
      name: ((S.state.plate_names || {})[plateIdx] || '').trim() || undefined, plates: plate.plates.count,
      bed_type: S.state.bed_type, orient: false, // Ausrichtung passiert vorher in der App (sichtbar, mit Anordnen)
      overrides: { machine: S.edits.machine, filament: S.edits.filament,
        // Profil-Änderungen gelten nur im Modus „Profil“; Schnellwahl kommt obendrauf
        process: { ...(quickState().mode === 'profile' ? S.edits.process : {}), ...quickOverrides() } },
    };
    let job;
    try { job = await send(body); } catch (e) {
      // kurzer Netz-Aussetzer beim Abschicken (WLAN-Wechsel, Display an): einmal neu versuchen
      if (!(e instanceof TypeError) && !/fetch|network|load/i.test(e.message)) throw e;
      st.textContent = 'Verbindung kurz weg – versuche erneut …';
      await new Promise(r => setTimeout(r, 2000));
      job = await send(body);
    }
    const t0 = Date.now();
    let j = job;
    const pre = plate.plates.count > 1 ? `Platte ${plateIdx + 1}/${plate.plates.count}: ` : '';
    let lostSince = 0;
    while (!['fertig', 'fehler'].includes(j.status)) {
      await new Promise(r => setTimeout(r, 700));
      // Verbindung kann kurz weg sein (Display aus, App im Hintergrund, WLAN-Wechsel) – der Server slict weiter
      try {
        j = await api('jobs/' + job.id);
        lostSince = 0;
      } catch (e) {
        if (!(e instanceof TypeError) && !/fetch|network|load/i.test(e.message)) throw e;
        lostSince = lostSince || Date.now();
        if (Date.now() - lostSince > 15 * 60000) throw new Error('Server seit 15 Minuten nicht erreichbar – das Ergebnis erscheint später unter „Vorschau“, falls das Slicen dort fertig wird.');
        st.innerHTML = `<div>${pre}Verbindung kurz unterbrochen – Slicen läuft auf dem Server weiter, verbinde neu …</div>`;
        await new Promise(r => setTimeout(r, 2000));
        continue;
      }
      const pr = j.progress || { percent: 0, text: 'Slice läuft' };
      st.innerHTML = `<div class="row space" style="margin:0"><span>${pre}${esc(pr.text)}</span><b>${pr.percent} %</b></div>` +
        `<div class="progress"><div style="width:${pr.percent}%"></div></div>` +
        `<div class="small muted">${Math.round((Date.now() - t0) / 1000)} s</div>`;
      btn.innerHTML = `<span class="bar" style="width:${pr.percent}%"></span>Slicen … ${pr.percent} %`;
    }
    if (j.status === 'fehler') throw new Error(j.error);
    const warns = (j.result && j.result.warnings) || [];
    if (warns.length) {
      st.className = 'note warn';
      st.innerHTML = `<b>⚠ Fertig, mit ${warns.length === 1 ? 'einer Warnung' : warns.length + ' Warnungen'}:</b>` +
        warns.map(w => `<div>• ${esc(w)}</div>`).join('');
      toast(`⚠ ${warns.length === 1 ? '1 Warnung' : warns.length + ' Warnungen'} beim Slicen – siehe Vorschau`, true);
    } else {
      st.className = 'note ok';
      st.textContent = 'Fertig ✔';
    }
    if (quiet) return job.id;
    await preview.refreshJobs(job.id);
    showView('preview');
    return job.id;
  } catch (e) {
    st.className = 'note err';
    st.textContent = 'Fehler beim Slicen: ' + (e instanceof TypeError || /failed to fetch/i.test(e.message)
      ? 'Server nicht erreichbar. Läuft das Add-on „Orca Server“? Ist das Handy im selben Netz? (Details im Add-on-Protokoll)'
      : e.message);
    if (quiet) throw e;
  } finally { btn.disabled = false; btn.innerHTML = btnLabel; }
}

// ---------------------------------------------------------------- Grundformen & Text
let shapeKind = 'cube';
function bindShapes() {
  $$('#shape-kind button').forEach(b => b.addEventListener('click', () => {
    shapeKind = b.dataset.kind;
    $$('#shape-kind button').forEach(x => x.classList.toggle('on', x === b));
    $('#shape-dims').classList.toggle('hidden', shapeKind === 'text');
    $('#shape-text').classList.toggle('hidden', shapeKind !== 'text');
  }));
}

async function addShape() {
  const body = shapeKind === 'text'
    ? { kind: 'text', text: $('#shape-txt').value, height: +$('#shape-th').value, depth: +$('#shape-td').value, font: $('#shape-font').value }
    : { kind: shapeKind, x: +$('#shape-x').value, y: +$('#shape-y').value, z: +$('#shape-z').value };
  try {
    toast('Erzeuge …');
    await plate.addShape(body);
    $('#modal-shapes').classList.add('hidden');
    toast('Hinzugefügt');
  } catch (e) { toast(e.message, true); }
}

// ---------------------------------------------------------------- Projekte & Export
const escP = t => String(t ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
async function openProjects() {
  $('#modal-projects').classList.remove('hidden');
  const list = await api('projects').catch(() => []);
  $('#proj-list').innerHTML = list.map(p => `<div class="item" data-id="${escP(p.id)}"><span class="grow"><b>${escP(p.name)}</b><br>
      <small class="muted">${new Date(p.saved * 1000).toLocaleString('de-DE', { dateStyle: 'short', timeStyle: 'short' })} · ${p.parts} Teile · ${p.plates} Platte(n)</small></span>
      <button data-open>Öffnen</button><button class="ghost danger" data-del>🗑</button></div>`).join('') || '<div class="muted">Noch keine Projekte gespeichert.</div>';
  $('#proj-list').querySelectorAll('.item').forEach(el => {
    el.querySelector('[data-open]').onclick = async () => {
      if (plate.objects.length && !(await dialog('Projekt öffnen? Die aktuelle Platte wird ersetzt (vorher ggf. speichern).', { okText: 'Öffnen' }))) return;
      await api(`projects/${el.dataset.id}/open`, { method: 'POST', json: {} });
      location.reload();
    };
    el.querySelector('[data-del]').onclick = async () => {
      if (!(await dialog('Projekt löschen?', { okText: 'Löschen' }))) return;
      await api(`projects/${el.dataset.id}`, { method: 'DELETE' });
      openProjects();
    };
  });
}

async function saveProject() {
  const name = $('#proj-name').value.trim();
  if (!name) return toast('Bitte einen Namen eingeben', true);
  await new Promise(r => setTimeout(r, 700));  // laufendes Speichern der Platte abwarten
  await api('projects', { method: 'POST', json: { name } });
  toast('Projekt gespeichert');
  $('#proj-name').value = '';
  openProjects();
}

async function exportPlate(kind) {
  const objs = plate.plateForSlicing();
  if (!objs.length) return toast('Keine Teile (ganz) auf der aktuellen Platte', true);
  toast('Exportiere …');
  try {
    const name = $('#proj-name').value.trim() || `Orca-Mobile-Platte-${plate.plates.active + 1}`;
    const r = kind === '3mf'
      ? await api('export/3mf', { method: 'POST', json: { name, objects: objs, machine: S.state.machine, process: quickBase(), filament: S.state.filament,
          filaments: slots(), flush_factor: S.state.flush_factor || 1, bed_type: S.state.bed_type,
          overrides: { machine: S.edits.machine, filament: S.edits.filament, process: { ...(quickState().mode === 'profile' ? S.edits.process : {}), ...quickOverrides() } } } })
      : await api('export/stl', { method: 'POST', json: { name, objects: objs } });
    const a = document.createElement('a');
    a.href = r.url; a.download = r.file.replace(/-[0-9a-f]{6}(\.\w+)$/, '$1');
    document.body.append(a); a.click(); a.remove();
    toast(`${kind.toUpperCase()} bereit (${(r.size / 1024).toFixed(0)} KB) – wird heruntergeladen`);
  } catch (e) { toast(e.message, true); }
}

async function deleteCurrentJob() {
  const id = S.currentJob;
  if (!id) return;
  if (!(await dialog('Diesen Slice löschen?', { okText: 'Löschen' }))) return;
  try {
    await api('jobs/' + id, { method: 'DELETE' });
    S.currentJob = null;
    toast('Slice gelöscht');
    await preview.refreshJobs();
  } catch (e) { toast(e.message, true); }
}

async function sliceAll() {
  const ids = [];
  for (let i = 0; i < plate.plates.count; i++) {
    if (!plate.plateCount(i)) continue;
    $('#slice-status').textContent = `Platte ${i + 1} von ${plate.plates.count} …`;
    try { ids.push(await slice(i, true)); } catch (e) { toast(`Platte ${i + 1}: ${e.message}`, true); return; }
  }
  if (!ids.length) return;
  await preview.refreshJobs(ids[0]);
  if (await dialog(`${ids.length} Platten gesliced. Alle in die Warteschlange? (Jeder Druck startet erst nach deiner Bestätigung „Platte leer“.)`, { okText: 'In Warteschlange' })) {
    await jobs.addToQueue(ids);
    showView('jobs');
  } else showView('preview');
}

// ---------------------------------------------------------------- Android: geteilte Dateien
function handleSharedFiles() {
  // Die Android-App lädt geteilte Dateien selbst hoch und ruft dann diese Funktion auf
  window.orcaAddUploaded = async infos => {
    for (const i of infos) await plate.addObject(i);
    showView('prepare');
    toast(`${infos.length} Modell(e) hinzugefügt`);
  };
  const p = new URLSearchParams(location.search).get('added');
  if (p) {
    try { window.orcaAddUploaded(JSON.parse(p)); } catch (_) { /* ignore */ }
    history.replaceState(null, '', location.pathname);
  }
}

boot();
