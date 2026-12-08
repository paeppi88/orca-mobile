// Modelle vom NAS laden: Netzwerkspeicher, den Home Assistant unter /share einbindet (nur lesen)
import { $, api, enc, toast } from './core.js';
import * as plate from './plate.js';

const esc = t => String(t ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const size = b => b > 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} kB`;
let cur = '';

export async function openNas(path = cur) {
  $('#modal-nas').classList.remove('hidden');
  const list = $('#nas-list');
  list.innerHTML = '<div class="muted">Lade …</div>';
  let r;
  try { r = await api('nas?path=' + enc(path)); } catch (e) {
    if (path) return openNas('');  // Ordner gibt es nicht mehr: zurück zum Anfang
    list.innerHTML = `<div class="muted">${esc(e.message)}</div>`;
    return;
  }
  if (!r.available || (!r.path && !r.dirs.length && !r.files.length)) {
    $('#nas-path').textContent = '';
    list.innerHTML = `<div class="note">Noch kein Netzwerkspeicher eingebunden. In Home Assistant unter
      <b>Einstellungen › System › Speicher › Netzwerkspeicher hinzufügen</b> das NAS mit der Verwendung
      <b>„Teilen“</b> einbinden – danach erscheinen die Ordner hier. Orca liest dort nur, es ändert und löscht nichts.</div>`;
    return;
  }
  cur = r.path;
  $('#nas-path').textContent = '🗄 ' + (r.path ? r.path.split('/').join(' › ') : 'Netzwerkspeicher');
  const up = r.path ? `<div class="item tap" data-act="nas-dir" data-path="${esc(r.path.split('/').slice(0, -1).join('/'))}"><span class="grow">⬆ Zurück</span></div>` : '';
  const dirs = r.dirs.map(d => `<div class="item tap" data-act="nas-dir" data-path="${esc((r.path ? r.path + '/' : '') + d.name)}"><span class="grow">📁 ${esc(d.name)}</span></div>`).join('');
  const files = r.files.map(f => `<div class="item"><span class="grow">📄 ${esc(f.name)}<br><small class="muted">${size(f.size)} · ${new Date(f.mtime * 1000).toLocaleDateString('de-DE')}</small></span>
      <button class="primary" data-act="nas-load" data-path="${esc((r.path ? r.path + '/' : '') + f.name)}">Laden</button></div>`).join('');
  list.innerHTML = up + dirs + files + (r.dirs.length || r.files.length ? '' : '<div class="muted">Keine Ordner oder Modelle (STL, 3MF, OBJ) hier.</div>');
}

export async function nasAction(a, b) {
  if (a === 'nas-close') $('#modal-nas').classList.add('hidden');
  else if (a === 'nas-dir') openNas(b.dataset.path);
  else if (a === 'nas-load') {
    const name = b.dataset.path.split('/').pop();
    b.disabled = true;
    toast(`Lade ${name} …`);
    try {
      const res = await api('nas/import', { method: 'POST', json: { path: b.dataset.path } });
      $('#modal-nas').classList.add('hidden');
      await plate.addLoaded(res);
    } catch (e) { toast(`${name}: ${e.message}`, true); } finally { b.disabled = false; }
  }
}
