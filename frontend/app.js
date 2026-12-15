/* PulseMex UI: vanilla JS, no dependencies. Builds DOM nodes and text only (never HTML strings), CSP-friendly. */
(() => {
'use strict';
const NS = 'http://www.w3.org/2000/svg';
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
const $ = (s, r = document) => r.querySelector(s);
const PROPS = new Set(['value', 'disabled', 'checked', 'selected', 'required', 'hidden', 'readOnly', 'multiple']);

/* ---------- DOM helpers ---------- */
function add(n, kids) {
  if (kids instanceof Node || typeof kids === 'string') kids = [kids];
  for (const k of kids) {
    if (k == null || k === false) continue;
    if (Array.isArray(k)) add(n, k);
    else n.append(k instanceof Node ? k : document.createTextNode(String(k)));
  }
}
function fill(node, ...kids) { node.replaceChildren(); add(node, kids); return node; }
function el(tag, a, ...kids) {
  const n = document.createElement(tag);
  if (a) for (const k in a) {
    const v = a[k];
    if (v == null || v === false) continue;
    if (k === 'class') n.className = v;
    else if (k === 'text') n.textContent = v;
    else if (k === 'style') for (const s in v) n.style.setProperty(s, v[s]);
    else if (k === 'dataset') Object.assign(n.dataset, v);
    else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
    else if (PROPS.has(k)) n[k] = v;
    else n.setAttribute(k, v === true ? '' : v);
  }
  add(n, kids);
  return n;
}
const ICONS = {
  home: 'M3 11l9-8 9 8M5 10v10h5v-6h4v6h5V10',
  clip: 'M9 3h6a1 1 0 011 1v1h2a1 1 0 011 1v14a1 1 0 01-1 1H6a1 1 0 01-1-1V6a1 1 0 011-1h2V4a1 1 0 011-1zM9 12h6M9 16h4',
  users: 'M16 21v-2a4 4 0 00-4-4H6a4 4 0 00-4 4v2M9 11a4 4 0 100-8 4 4 0 000 8zM22 21v-2a4 4 0 00-3-3.87M16 3.13a4 4 0 010 7.75',
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM14 14h7v7h-7zM3 14h7v7H3z',
  pill: 'M10.5 20.5a5 5 0 01-7-7l7-7a5 5 0 017 7zM8.5 8.5l7 7',
  scroll: 'M8 21h12a2 2 0 002-2v-2H10v2a2 2 0 01-2 2zm0 0a2 2 0 01-2-2V5a2 2 0 00-2-2H4a2 2 0 00-2 2v2h4M16 7h-6M16 11h-6',
  key: 'M21 2l-2 2m-7.6 7.6a5.5 5.5 0 11-7.8 7.8 5.5 5.5 0 017.8-7.8zm0 0L15.5 7.5m0 0l3 3L22 7l-3-3',
  logout: 'M9 21H5a2 2 0 01-2-2V5a2 2 0 012-2h4M16 17l5-5-5-5M21 12H9',
  plus: 'M12 5v14M5 12h14', search: 'M21 21l-4.3-4.3M17 11a6 6 0 11-12 0 6 6 0 0112 0z', x: 'M18 6L6 18M6 6l12 12',
  check: 'M20 6L9 17l-5-5', arrow: 'M5 12h14M13 6l6 6-6 6', dl: 'M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4M7 10l5 5 5-5M12 15V3',
  shield: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z', flask: 'M9 3h6M10 3v6L4.5 18.5A2 2 0 006.2 21h11.6a2 2 0 001.7-2.5L14 9V3',
  scan: 'M3 7V5a2 2 0 012-2h2M17 3h2a2 2 0 012 2v2M21 17v2a2 2 0 01-2 2h-2M7 21H5a2 2 0 01-2-2v-2M7 12h10',
  desk: 'M3 10h18v4H3zM6 14v6M18 14v6M7 10V6h10v4', steth: 'M6 3v6a4 4 0 008 0V3M10 13v3a4 4 0 008 0v-1M18 11a2 2 0 100-4 2 2 0 000 4z',
  lock: 'M5 11h14v10H5zM8 11V7a4 4 0 018 0v4', edit: 'M12 20h9M16.5 3.5a2.1 2.1 0 013 3L7 19l-4 1 1-4z',
  activity: 'M22 12h-4l-3 9L9 3l-3 9H2', dash: 'M3 3h7v9H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 16h7v5H3z',
  fileSig: 'M14 3H6a2 2 0 00-2 2v14a2 2 0 002 2h12a2 2 0 002-2V9zM14 3v6h6M9 13h6M9 17h4', building: 'M3 21h18M6 21V5a1 1 0 011-1h6a1 1 0 011 1v16M14 9h3a1 1 0 011 1v11M9 8h2M9 12h2M9 16h2',
  userplus: 'M16 21v-2a4 4 0 00-4-4H6a4 4 0 00-4 4v2M9 11a4 4 0 100-8 4 4 0 000 8zM19 8v6M22 11h-6', printer: 'M6 9V2h12v7M6 18H4a2 2 0 01-2-2v-5a2 2 0 012-2h16a2 2 0 012 2v5a2 2 0 01-2 2h-2M6 14h12v8H6z',
  paperclip: 'M21.4 11.1l-9.2 9.2a6 6 0 01-8.5-8.5l9.2-9.2a4 4 0 015.7 5.7l-9.2 9.2a2 2 0 01-2.8-2.8l8.5-8.5', shieldcheck: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10zM9 12l2 2 4-4',
  alert: 'M12 9v4M12 17h.01M10.3 3.9L1.8 18a2 2 0 001.7 3h17a2 2 0 001.7-3L13.7 3.9a2 2 0 00-3.4 0z', clock: 'M12 6v6l4 2M21 12a9 9 0 11-18 0 9 9 0 0118 0z',
  trash: 'M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6', upload: 'M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4M17 8l-5-5-5 5M12 3v12', pkg: 'M21 8l-9-5-9 5v8l9 5 9-5zM3 8l9 5 9-5M12 13v8',
  sheet: 'M3 3h18v18H3zM3 9h18M3 15h18M9 3v18', refresh: 'M21 12a9 9 0 11-3-6.7L21 8M21 3v5h-5', eye: 'M1 12s4-8 11-8 11 8 11 8-4 8-11 8S1 12 1 12zM12 15a3 3 0 100-6 3 3 0 000 6z',
};
function ico(name) {
  const s = document.createElementNS(NS, 'svg');
  s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('class', 'ico'); s.setAttribute('aria-hidden', 'true');
  const p = document.createElementNS(NS, 'path'); p.setAttribute('d', ICONS[name] || ICONS.x); s.append(p);
  return s;
}
const DEPT_ICON = { frontdesk: 'desk', doctor: 'steth', radiology: 'scan', lab: 'flask', pharmacy: 'pill', hod_admin: 'shield' };
const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' });
function ago(iso) {
  if (!iso) return '';
  const d = (new Date(iso) - Date.now()) / 1000, a = Math.abs(d);
  if (a < 45) return 'just now';
  if (a < 3600) return rtf.format(Math.round(d / 60), 'minute');
  if (a < 86400) return rtf.format(Math.round(d / 3600), 'hour');
  if (a < 2592000) return rtf.format(Math.round(d / 86400), 'day');
  return new Date(iso).toLocaleDateString();
}
const fdt = iso => iso ? new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '';
const chip = (text, cls = '') => el('span', { class: 'chip ' + cls, text });
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const initials = s => ((String(s || '?').match(/[A-Za-z0-9]+/g) || ['?']).slice(0, 2).map(w => w[0].toUpperCase()).join(''));

/* ---------- state, storage ---------- */
const S = { meta: null, token: null, me: null, adminToken: null, adminMe: null, license: null, mask: false, dirty: false, rxPatient: null, route: null, cleanup: null };
const store = {
  get(k) { try { return sessionStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { v == null ? sessionStorage.removeItem(k) : sessionStorage.setItem(k, v); } catch { /* private mode */ } },
};
const parse = s => { try { return JSON.parse(s); } catch { return null; } };
function persist() {
  store.set('pm.t', S.token); store.set('pm.me', S.me && JSON.stringify(S.me));
  store.set('pm.at', S.adminToken); store.set('pm.am', S.adminMe && JSON.stringify(S.adminMe));
}
function restore() {
  S.token = store.get('pm.t'); S.me = parse(store.get('pm.me'));
  S.adminToken = store.get('pm.at'); S.adminMe = parse(store.get('pm.am'));
  if (!S.token || !S.me) { S.token = S.me = S.adminToken = S.adminMe = null; }
}
const roleLabel = r => (S.meta && S.meta.roles && S.meta.roles[r]) || DEFAULT_ROLES[r] || r;

/* ---------- API with stale-while-revalidate cache ---------- */
async function api(method, path, body, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (S.token) headers.Authorization = 'Bearer ' + S.token;
  const init = { method, headers };
  if (body instanceof Blob) init.body = body;
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(body); }
  let res;
  try { res = await fetch('/api' + path, init); }
  catch { throw Object.assign(new Error('Cannot reach the server. Check the network and try again.'), { status: 0 }); }
  if (res.status === 401 && S.token && path !== '/auth/change-password') {
    logout('Your session ended. Please sign in again.');
    throw Object.assign(new Error('Session ended'), { status: 401 });
  }
  if (opts.blob) {
    if (!res.ok) throw Object.assign(new Error('Download failed'), { status: res.status });
    const blob = await res.blob();
    if (!opts.withMeta) return blob;
    const m = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') || '');
    return { blob, name: m ? m[1] : null };
  }
  const txt = await res.text(), data = txt ? parse(txt) : null;
  if (!res.ok) {
    const d = data && data.detail;
    throw Object.assign(new Error(typeof d === 'string' ? d : 'Please check the highlighted fields and try again.'), { status: res.status });
  }
  return data;
}
const cache = new Map();
const get = (path, ttl = 20000) => {
  const c = cache.get(path);
  if (c && Date.now() - c.t < ttl) return Promise.resolve(c.v);
  return api('GET', path).then(v => (cache.set(path, { t: Date.now(), v }), v));
};
const peek = path => (cache.get(path) || {}).v;
const bust = prefix => { for (const k of [...cache.keys()]) if (k.startsWith(prefix)) cache.delete(k); };
const prefetch = path => { get(path, 15000).catch(() => {}); };
async function download(path, filename) {
  const r = await api('GET', path, undefined, { blob: true, withMeta: true });
  const a = el('a', { href: URL.createObjectURL(r.blob), download: r.name || filename });
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}

/* ---------- overlays: toast, modal, drawer ---------- */
const layer = () => $('#layer');
const openStack = [];
document.addEventListener('keydown', e => { if (e.key === 'Escape' && openStack.length) openStack[openStack.length - 1].close(); });
function toast(msg, kind = 'ok') {
  let w = $('.toast-wrap');
  if (!w) { w = el('div', { class: 'toast-wrap' }); layer().append(w); }
  const t = el('div', { class: 'toast ' + kind, role: 'status' }, ico(kind === 'bad' ? 'x' : 'check'), msg);
  w.append(t);
  setTimeout(() => { t.classList.add('out'); setTimeout(() => t.remove(), 240); }, kind === 'bad' ? 5200 : 3000);
}
async function busy(btn, fn) {
  if (btn.dataset.busy) return;
  btn.dataset.busy = '1'; btn.classList.add('loading');
  try { return await fn(); } finally { delete btn.dataset.busy; btn.classList.remove('loading'); }
}
function overlay(kind, { title, body, actions = [], dismissable = true, onClose, wide }) {
  const scrim = el('div', { class: 'scrim' });
  const box = el('div', { class: kind + (wide ? ' wide' : ''), role: 'dialog', 'aria-modal': 'true', 'aria-label': typeof title === 'string' ? title : 'Details' });
  let closed = false;
  const h = {
    el: box,
    close() {
      if (closed) return; closed = true;
      const i = openStack.indexOf(h); if (i >= 0) openStack.splice(i, 1);
      scrim.classList.remove('in'); box.classList.remove('in');
      setTimeout(() => { scrim.remove(); box.remove(); }, reduced ? 0 : 340);
      if (onClose) onClose();
    },
  };
  const x = dismissable && el('button', { class: 'btn ghost sm', type: 'button', 'aria-label': 'Close', onclick: h.close }, ico('x'));
  const head = el('div', { class: kind + '-h' }, typeof title === 'string' ? el('h2', { text: title }) : title, el('span', { class: 'spacer' }), x);
  const bodyEl = el('div', { class: kind + '-b' }, body);
  const foot = actions.length ? el('div', { class: 'modal-f' }, actions.map(a => {
    const b = el('button', { class: 'btn ' + (a.kind || ''), type: 'button', text: a.label });
    b.addEventListener('click', () => busy(b, async () => { if (a.onClick && (await a.onClick(h, b)) === false) return; if (!a.keepOpen) h.close(); }));
    return b;
  })) : null;
  box.append(head, bodyEl, ...(foot ? [foot] : []));
  layer().append(scrim, box);
  if (dismissable) scrim.addEventListener('click', h.close);
  requestAnimationFrame(() => { scrim.classList.add('in'); box.classList.add('in'); const f = $('input,select,textarea', bodyEl); if (f && kind === 'modal') f.focus({ preventScroll: true }); });
  openStack.push(h);
  h.body = bodyEl; h.head = head;
  return h;
}
const modal = o => overlay('modal', o);
const drawer = o => overlay('drawer', o);
const confirmBox = (title, text, label = 'Confirm', kind = 'primary') => new Promise(res => {
  let done = false; const fin = v => { if (!done) { done = true; res(v); } };
  modal({ title, body: el('p', { text }), onClose: () => fin(false), actions: [{ label: 'Cancel' }, { label, kind, onClick: () => fin(true) }] });
});

/* ---------- small UI parts ---------- */
const field = (label, input, hint) => el('div', { class: 'field' }, el('label', { text: label }), input, hint && el('div', { class: 'hint', text: hint }));
const skeleton = (n = 4) => el('div', {}, Array.from({ length: n }, () => el('div', { class: 'skel-block' })));
const empty = (title, text) => el('div', { class: 'empty' }, el('b', { text: title }), text);
function failed(root, e, retry) {
  root.replaceChildren(el('div', { class: 'card empty' }, el('b', { text: 'Something went wrong' }), e.message || String(e),
    retry && el('div', { style: { 'margin-top': '14px' } }, el('button', { class: 'btn', type: 'button', onclick: retry }, ico('refresh'), 'Try again'))));
}
function countUp(node, to) {
  if (reduced || to < 2) { node.textContent = to; return; }
  const t0 = performance.now(), dur = 650;
  const step = t => { const k = Math.min(1, (t - t0) / dur); node.textContent = Math.round(to * (1 - Math.pow(1 - k, 3))); if (k < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
}
function tempPassword(title, username, pw) {
  const copy = el('button', { class: 'btn sm', type: 'button' }, 'Copy');
  copy.addEventListener('click', async () => { try { await navigator.clipboard.writeText(pw); copy.textContent = 'Copied'; } catch { copy.textContent = 'Select & copy'; } });
  modal({ title, actions: [{ label: 'Done', kind: 'primary' }], body: el('div', {},
    el('p', {}, 'Give this temporary password to ', el('b', { text: username }), '. It is shown only once and must be changed at first sign-in.'),
    el('div', { class: 'pw-box' }, el('span', { class: 'mono', text: pw }), copy)) });
}

/* ---------- navigation model (what each department may open) ---------- */
const PAGES = {                       // route: [sidebar label, icon, page title]
  dashboard: ['Overview Dashboard', 'dash', 'Dashboard'],
  patients: ['Patient Records', 'users', 'Patients'],
  prescription: ['Prescription & OPD Notes', 'fileSig', 'Prescription'],
  department: ['Department Modules', 'building', 'Departments'],
  exports: ['Excel Exports', 'sheet', 'Excel Exports'],
  staff: ['Staff Accounts', 'userplus', 'Staff Accounts'],
  stock: ['Pharmacy Stock', 'pkg', 'Pharmacy Stock'],
  ledger: ['Audit Ledger', 'scroll', 'Audit Ledger'],
  licence: ['Licence & Subscription', 'key', 'Licence'],
};
const NAV = {
  frontdesk: ['dashboard', 'patients', 'department', 'exports'],
  doctor: ['dashboard', 'patients', 'prescription', 'department', 'exports'],
  radiology: ['dashboard', 'patients', 'department', 'exports'],
  lab: ['dashboard', 'patients', 'department', 'exports'],
  pharmacy: ['dashboard', 'patients', 'department', 'exports'],
  hod_admin: ['dashboard', 'patients', 'prescription', 'department', 'exports', '--Administration', 'staff', 'stock', 'ledger', 'licence'],
};
const navFor = () => NAV[S.me && S.me.role] || [];
const routesFor = () => navFor().filter(r => !r.startsWith('--'));
const homeRoute = () => 'dashboard';
const can = (...roles) => !!S.me && roles.includes(S.me.role);
let navId = 0, VIEWS = {};

function go(route) { if (location.hash === '#/' + route) navigate(); else location.hash = '#/' + route; }
function navigate() {
  if (!S.token || !S.me) return;
  let route = location.hash.replace(/^#\/?/, '').split('?')[0];
  if (!routesFor().includes(route)) { route = homeRoute(); history.replaceState(null, '', '#/' + route); }
  if (S.cleanup) { S.cleanup(); S.cleanup = null; }          // pages can register listeners to drop on leave
  S.route = route;
  const id = ++navId, stale = () => id !== navId;
  document.querySelectorAll('.nav a').forEach(a => a.classList.toggle('on', a.dataset.r === route));
  moveIndicator();
  $('#title').textContent = PAGES[route][2];
  $('#top-actions').replaceChildren();
  const v = el('section', { id: 'view', class: 'view' });
  $('#view').replaceWith(v);
  const page = $('.page'); if (page) page.scrollTop = 0;
  VIEWS[route](v, stale);          // motion comes from the CSS rise animation on the new view: it never blocks clicks
}
function moveIndicator() {
  const a = $('.nav a.on'), ind = $('.nav-ind');
  if (!a || !ind) return;
  ind.style.setProperty('--y', a.offsetTop + 'px');
  requestAnimationFrame(() => ind.classList.add('show'));
}
// leaving a page with unsaved clinical notes asks first
addEventListener('hashchange', () => {
  if (S.dirty && S.route && location.hash !== '#/' + S.route) {
    const target = location.hash.replace(/^#\/?/, '');
    history.replaceState(null, '', '#/' + S.route);
    confirmBox('Discard unsaved changes?', 'This prescription has changes that are not saved yet.', 'Discard', 'danger').then(ok => { if (ok) { S.dirty = false; go(target); } });
    return;
  }
  navigate();
});
addEventListener('beforeunload', e => { if (S.dirty) { e.preventDefault(); e.returnValue = ''; } });

/* ---------- session: login, logout, idle timeout, department sessions ---------- */
let idleAt = Date.now(), idleTimer = null, bannerTimer = null;
const touch = () => { idleAt = Date.now(); };
['pointerdown', 'keydown'].forEach(ev => addEventListener(ev, touch, { passive: true }));
function startIdle() {
  clearInterval(idleTimer); touch();
  idleTimer = setInterval(() => { if (S.token && Date.now() - idleAt > 15 * 60 * 1000) logout('Signed out after 15 minutes of inactivity.'); }, 30000);
}
function logout(msg) {
  clearInterval(idleTimer); clearInterval(bannerTimer);
  S.token = S.me = S.adminToken = S.adminMe = null; S.dirty = false; cache.clear(); persist();
  openStack.slice().forEach(o => o.close());
  showLogin(msg);
}
let addTenantField = null;
const ROLE_UI = {
  frontdesk: { icon: 'userplus', color: '#10b981' }, doctor: { icon: 'steth', color: '#0ea5e9' }, radiology: { icon: 'fileSig', color: '#8b5cf6' },
  lab: { icon: 'flask', color: '#f59e0b' }, pharmacy: { icon: 'pill', color: '#f43f5e' }, hod_admin: { icon: 'shield', color: '#2563eb' },
};
const ROLE_ORDER = Object.keys(ROLE_UI);
const DEFAULT_ROLES = { frontdesk: 'Front Desk / Intake', doctor: 'Doctor / OPD', radiology: 'X-Ray / Radiology', lab: 'Laboratory', pharmacy: 'Pharmacy', hod_admin: 'Administration (HOD)' };
function portalHead() {
  const status = el('span', { text: 'System Status: checking…' }), dot = el('span', { class: 'dot' });
  fetch('/api/health/live').then(r => { if (!r.ok) throw 0; status.textContent = 'System Status: Fully Operational (Offline LAN Ready)'; })
    .catch(() => { status.textContent = 'System Status: Server unreachable'; dot.style.background = 'var(--rose4)'; });
  return el('div', { class: 'portal-head' },
    el('div', { class: 'row nowrap', style: { gap: '12px' } }, el('div', { class: 'brand-ic' }, ico('activity')),
      el('div', {}, el('div', { class: 'wordmark', text: 'PULSEMEX' }), el('div', { class: 'xs muted', text: 'Next-Gen Offline-Resilient Hospital Network' }))),
    el('div', { class: 'sys-pill' }, dot, status));
}
const portalFoot = () => el('div', { class: 'portal-foot' }, el('span', { text: '© 2026 PulseMex Healthcare Technologies. Developed by Dhairya Navale.' }),
  el('b', { text: 'Encrypted SHA-256 Ledger • Zero Cloud Reliance Architecture' }));
function showLogin(msg) {
  const cards = ROLE_ORDER.map((r, i) => {
    const u = ROLE_UI[r];
    return el('button', { class: 'pcard', type: 'button', style: { '--c': u.color, '--i': i }, dataset: { role: r }, onclick: () => signInStep(r) },
      el('div', { class: 'top' }, el('div', { class: 'pic' }, ico(u.icon)), el('span', { class: 'tagpill', text: r === 'hod_admin' ? 'Administrator' : 'Active Terminal' })),
      el('div', {}, el('h3', { text: DEFAULT_ROLES[r] }), el('p', { text: r === 'hod_admin' ? 'Staff accounts, department access, audit ledger and licence.' : 'Access restricted patient modules & action protocols.' })),
      el('div', { class: 'go' }, el('span', { text: 'Launch Workspace' }), ico('arrow')));
  });
  $('#app').replaceChildren(el('div', { class: 'portal' }, portalHead(),
    el('div', { class: 'portal-mid' }, el('h2', { text: 'Select Portal Access Module' }), el('p', { text: 'Choose your department profile to enter the PulseMex medical dashboard' }),
      msg && el('div', { class: 'err', role: 'alert', style: { 'text-align': 'center', 'margin-bottom': '16px' }, text: msg }), el('div', { class: 'portal-grid' }, cards)), portalFoot()));
}
function signInStep(role) {
  const u = ROLE_UI[role];
  const user = el('input', { id: 'u', autocomplete: 'username', autocapitalize: 'none', spellcheck: false });
  const pass = el('input', { id: 'p', type: 'password', autocomplete: 'current-password' });
  let ten = null; const slot = el('div');
  addTenantField = () => { if (ten) return; ten = el('input', { id: 't', placeholder: 'e.g. city-care', autocapitalize: 'none' }); slot.append(field('Hospital', ten)); };
  if (S.meta && S.meta.multi_tenant) addTenantField();
  const err = el('div', { class: 'err', role: 'alert' });
  const btn = el('button', { class: 'btn primary', type: 'submit', style: { width: '100%', height: '42px' } }, 'Sign in');
  const form = el('form', { class: 'signin', novalidate: true },
    el('div', { class: 'who' }, el('div', { class: 'pic', style: { background: u.color } }, ico(u.icon)), el('div', {}, el('h2', { text: DEFAULT_ROLES[role] }), el('div', { class: 'muted sm', text: 'Sign in to your workspace' }))),
    slot, field('Username', user), field('Password', pass), err, btn,
    el('button', { class: 'btn ghost', type: 'button', style: { width: '100%', 'margin-top': '8px' }, onclick: () => showLogin() }, 'Back to portals'));
  form.addEventListener('submit', e => {
    e.preventDefault();
    if (!user.value.trim() || !pass.value) { err.textContent = 'Enter your username and password.'; return; }
    busy(btn, async () => {
      try {
        const r = await api('POST', '/auth/login', { username: user.value.trim(), password: pass.value, tenant: (ten && ten.value.trim()) || undefined });
        if (r.user.role !== role) throw new Error(`This account belongs to ${DEFAULT_ROLES[r.user.role] || r.user.role}. Go back and choose that portal.`);
        S.token = r.token; S.adminToken = S.adminMe = null; S.license = r.license; cache.clear();
        S.me = { username: r.user.username, role: r.user.role, display: r.user.display_name, tenant: r.tenant };
        persist(); boot(r.must_change_password);
      } catch (ex) { err.textContent = ex.message; form.classList.remove('shake'); void form.offsetWidth; form.classList.add('shake'); pass.select(); }
    });
  });
  $('#app').replaceChildren(el('div', { class: 'portal' }, portalHead(), form, portalFoot()));
  user.focus();
}
function pwStrength(p) { let s = 0; if (p.length >= 10) s++; if (/[A-Z]/.test(p) && /[a-z]/.test(p)) s++; if (/\d/.test(p)) s++; if (/[^A-Za-z0-9]/.test(p) || p.length >= 14) s++; return s; }
function forcePasswordChange() {
  const o = el('input', { type: 'password', autocomplete: 'current-password' }), n = el('input', { type: 'password', autocomplete: 'new-password' }), c = el('input', { type: 'password', autocomplete: 'new-password' });
  const meter = el('i'), err = el('div', { class: 'err' });
  n.addEventListener('input', () => { const k = pwStrength(n.value); meter.style.setProperty('--w', k / 4); meter.style.background = ['var(--red)', 'var(--red)', 'var(--orange)', 'var(--yellow)', 'var(--green)'][k]; });
  modal({ title: 'Choose a new password', dismissable: false,
    body: el('div', {}, el('p', { class: 'muted', text: 'Your account uses a temporary password. Set your own to continue.' }),
      field('Temporary password', o), field('New password', n, '10+ characters with an uppercase letter and a digit'), el('div', { class: 'meter', style: { 'margin-bottom': '14px' } }, meter), field('Repeat new password', c), err),
    actions: [{ label: 'Save password', kind: 'primary', onClick: async () => {
      err.textContent = '';
      if (n.value !== c.value) { err.textContent = 'The new passwords do not match.'; return false; }
      try { await api('POST', '/auth/change-password', { old_password: o.value, new_password: n.value }); toast('Password updated'); }
      catch (ex) { err.textContent = ex.message; return false; }
    } }] });
}
async function enterDept(role, btn) {
  await busy(btn, async () => {
    try {
      const r = await api('POST', '/admin/enter-department', { role });
      S.adminToken = S.token; S.adminMe = S.me; S.token = r.token; cache.clear();
      const me = await api('GET', '/auth/me');
      S.me = { username: me.username, role: me.role, display: (S.adminMe && S.adminMe.display) || me.username, tenant: me.tenant, acting: true };
      persist(); location.hash = '#/' + homeRoute(); buildShell(); navigate(); toast('Opened the ' + r.department + ' workspace');
    } catch (e) { if (S.adminToken) { S.token = S.adminToken; S.me = S.adminMe; S.adminToken = null; persist(); } toast(e.message, 'bad'); }
  });
}
function exitDept(expired) {
  if (!S.adminToken) return;
  S.token = S.adminToken; S.me = S.adminMe; S.adminToken = S.adminMe = null; cache.clear(); persist();
  S.dirty = false; location.hash = '#/' + homeRoute(); buildShell(); navigate(); toast(expired ? 'Department session expired. Back to administration.' : 'Back to administration');
}
function tokenExp(t) { const p = parse(atob((t.split('.')[1] || '').replace(/-/g, '+').replace(/_/g, '/'))); return p ? p.exp * 1000 : 0; }
function renderBanner() {
  clearInterval(bannerTimer);
  const b = $('#banner'); b.replaceChildren();
  if (!S.adminToken) return;
  const left = el('b', { class: 'mono' }), exp = tokenExp(S.token);
  const tick = () => { const s = Math.max(0, Math.round((exp - Date.now()) / 1000)); left.textContent = Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); if (s <= 0) exitDept(true); };
  b.append(el('div', { class: 'banner' }, ico('eye'), el('span', {}, 'Viewing the ', el('b', { text: roleLabel(S.me.role) }), ' workspace as administrator. Actions are logged under your name.'),
    el('span', { class: 'spacer' }), el('span', { class: 'muted sm' }, 'Expires in ', left), el('button', { class: 'btn sm', type: 'button', onclick: () => exitDept(false) }, 'Exit to admin')));
  tick(); bannerTimer = setInterval(tick, 1000);
}

/* ---------- privacy mode (names shown as record IDs, phone hidden) ---------- */
const FULL_ACCESS = ['doctor', 'hod_admin'];
const pname = p => (S.mask ? p.masked_id : p.name);
const pphone = ph => (!ph ? '' : S.mask ? '•••• ••••' : ph);
function drawPrivacy() {
  const on = !!S.mask, full = can(...FULL_ACCESS), b = $('#mask-badge'), pill = $('#priv');
  if (b) { b.textContent = on ? 'ON' : 'OFF'; b.className = 'badge' + (on ? ' on' : ''); }
  if (pill) fill(pill, el('span', { class: 'muted', text: 'Privacy Mode:' }),
    el('button', { type: 'button', class: on || !full ? 'on' : '', onclick: toggleMask, text: on ? 'ID Masked' : full ? 'Show Full PII' : 'Role-masked' }));
}
function toggleMask() { S.mask = !S.mask; store.set('pm.mask', S.mask ? '1' : null); drawPrivacy(); navigate(); }

/* ---------- shell ---------- */
function buildShell() {
  const me = S.me;
  const warm = r => () => {
    if (['dashboard', 'patients', 'prescription', 'department'].includes(r)) prefetch('/patients?limit=200');
    if (r === 'stock' && can('pharmacy', 'hod_admin', 'doctor')) prefetch('/pharmacy/stock');
    if (r === 'staff') prefetch('/admin/users');
  };
  const nav = el('nav', { class: 'nav', 'aria-label': 'Sections' }, el('div', { class: 'nav-ind' }),
    navFor().map(r => {
      if (r.startsWith('--')) return el('div', { class: 'nav-sec', text: r.slice(2) });
      const a = el('a', { href: '#/' + r, dataset: { r } }, ico(PAGES[r][1]), el('span', { text: PAGES[r][0] }));
      a.addEventListener('pointerenter', warm(r)); a.addEventListener('focus', warm(r));
      return a;
    }));
  $('#app').replaceChildren(el('div', { class: 'shell' },
    el('aside', { class: 'side' },
      el('div', { class: 'side-top' },
        el('div', { class: 'brand' }, el('div', { class: 'brand-ic' }, ico('activity')), el('div', {}, el('b', { text: 'PULSEMEX' }), el('small', { text: 'HMS Enterprise' }))),
        el('div', { class: 'me' }, el('div', { class: 'avatar', text: initials(me.display || me.username) }), el('div', {}, el('b', { text: me.display || me.username }), el('small', { text: roleLabel(me.role) }))),
        nav),
      el('div', { class: 'side-foot' },
        el('button', { class: 'mask-btn', type: 'button', onclick: toggleMask }, el('span', { class: 'row nowrap', style: { gap: '8px' } }, ico('shieldcheck'), 'PII ID Masking'), el('span', { id: 'mask-badge', class: 'badge', text: 'OFF' })),
        el('button', { class: 'logout', type: 'button', 'aria-label': 'Switch portal / log out', onclick: () => logout() }, ico('logout'), el('span', { class: 'lbl', text: 'Switch Portal / Logout' })))),
    el('main', { class: 'main' },
      el('header', { class: 'topbar' },
        el('div', { class: 'l' }, el('h2', { id: 'title', class: 'title' }), el('span', { class: 'vsep' }), el('span', { class: 'dept-label' }, 'Department: ', el('b', { text: roleLabel(me.role) }))),
        el('div', { class: 'r' }, el('div', { id: 'priv', class: 'priv-pill' }), el('div', { id: 'top-actions', class: 'row nowrap' }))),
      el('div', { id: 'banner' }),
      el('div', { class: 'page' }, el('div', { class: 'page-in' }, el('section', { id: 'view', class: 'view' }))))));
  drawPrivacy(); renderBanner(); startIdle();
}
async function boot(mustChange) {
  buildShell();
  if (!location.hash || !routesFor().some(r => '#/' + r === location.hash)) history.replaceState(null, '', '#/' + homeRoute());
  navigate();
  if (mustChange) forcePasswordChange();
}
/* ---------- generic stale-while-revalidate loader ---------- */
function swr(path, root, stale, draw) {
  const hit = peek(path);
  if (hit) draw(hit); else root.replaceChildren(skeleton());
  const retry = () => { root.replaceChildren(skeleton()); swr(path, root, stale, draw); };
  return get(path, 0).then(v => { if (stale()) return; if (!hit || JSON.stringify(v) !== JSON.stringify(hit)) draw(v); })
    .catch(e => { if (!stale() && !hit && e.status !== 401) failed(root, e, retry); });
}

/* ======================= ADMIN VIEWS (hod_admin only) ======================= */
const BAND_COLOR = { Red: 'var(--red)', Orange: 'var(--orange)', Yellow: 'var(--yellow)', Green: 'var(--green)' };
let staffFilter = '';

function deptGrid(depts) {
  return el('div', { class: 'grid c3' }, depts.filter(d => d.role !== 'hod_admin').map((d, i) => {
    const enter = el('button', { class: 'btn primary sm', type: 'button', dataset: { role: d.role } }, 'Enter workspace', ico('arrow'));
    enter.addEventListener('click', () => enterDept(d.role, enter));
    return el('div', { class: 'card dept', style: { animation: 'rise .4s var(--ease) both', 'animation-delay': i * 45 + 'ms' } },
      el('div', { class: 'row' }, el('div', { class: 'tile' }, ico(DEPT_ICON[d.role])), el('div', {}, el('b', { text: d.label }), el('div', { class: 'muted sm', text: `${d.staff_active} of ${d.staff_total} staff active` }))),
      el('div', { class: 'row' }, enter, el('button', { class: 'btn sm', type: 'button', onclick: () => { staffFilter = d.role; go('staff'); } }, 'Staff')));
  }));
}
function viewStaff(root, stale) {
  let users = [], q = '', dept = staffFilter; staffFilter = '';
  const search = el('input', { placeholder: 'Search staff…', 'aria-label': 'Search staff' });
  const sel = el('select', { 'aria-label': 'Department filter', style: { width: 'auto' } }, el('option', { value: '', text: 'All departments' }),
    Object.keys(S.meta.roles || {}).map(r => el('option', { value: r, text: roleLabel(r) })));
  sel.value = dept;
  const tbody = el('tbody');
  const meName = S.me.username;
  function rows(anim = true) {
    const ql = q.toLowerCase();
    const list = users.filter(u => (!dept || u.role === dept) && (!ql || u.username.includes(ql) || u.display_name.toLowerCase().includes(ql)));
    tbody.className = anim ? '' : 'noanim';
    if (!list.length) { tbody.replaceChildren(el('tr', {}, el('td', { colspan: 5 }, empty('No staff found', 'Try another search or add a staff account.')))); return; }
    tbody.replaceChildren(...list.map((u, i) => {
      const self = u.username === meName;
      return el('tr', { style: { '--i': Math.min(i, 14) } },
        el('td', {}, el('div', { class: 'row nowrap' }, el('div', { class: 'avatar', text: initials(u.display_name) }), el('div', {}, el('b', { text: u.display_name }), el('div', { class: 'muted sm mono', text: u.username + (self ? ' (you)' : '') })))),
        el('td', {}, chip(u.department, 'plain')),
        el('td', {}, chip(u.active ? 'Active' : 'Disabled', u.active ? 'ok' : 'bad')),
        el('td', {}, u.must_change_password ? chip('Must change password', 'warn') : el('span', { class: 'muted', text: '—' })),
        el('td', { class: 'act' }, el('div', { class: 'row nowrap', style: { 'justify-content': 'flex-end' } },
          el('button', { class: 'switch', type: 'button', role: 'switch', 'aria-checked': String(u.active), 'aria-label': (u.active ? 'Disable ' : 'Enable ') + u.display_name, title: self ? 'You cannot disable yourself' : '', disabled: self, dataset: { act: 'toggle', u: u.username } }),
          el('button', { class: 'btn sm', type: 'button', dataset: { act: 'reset', u: u.username }, disabled: self }, ico('key'), 'Reset'),
          el('button', { class: 'btn sm', type: 'button', dataset: { act: 'edit', u: u.username } }, ico('edit'), 'Edit'))));
    }));
  }
  tbody.addEventListener('click', async e => {
    const b = e.target.closest('[data-act]'); if (!b || b.disabled) return;
    const u = users.find(x => x.username === b.dataset.u); if (!u) return;
    if (b.dataset.act === 'toggle') {
      const want = !u.active; u.active = want; rows(false);                      // optimistic
      try { await api('PATCH', '/admin/users/' + u.username, { active: want }); bust('/admin/'); toast((want ? 'Enabled ' : 'Disabled ') + u.display_name); }
      catch (ex) { u.active = !want; rows(false); toast(ex.message, 'bad'); }
    } else if (b.dataset.act === 'reset') {
      if (await confirmBox('Reset password?', `${u.display_name} will be signed out and must use a new temporary password.`, 'Reset password', 'danger')) {
        try { const r = await api('POST', `/admin/users/${u.username}/reset-password`); bust('/admin/'); tempPassword('New temporary password', u.username, r.temporary_password); load(); } catch (ex) { toast(ex.message, 'bad'); }
      }
    } else staffForm(u);
  });
  function staffForm(u) {
    const isNew = !u, name = el('input', { value: u ? u.display_name : '' }), uname = el('input', { value: u ? u.username : '', readOnly: !isNew, autocapitalize: 'none', placeholder: 'e.g. asha.patil' });
    const role = el('select', {}, Object.keys(S.meta.roles).map(r => el('option', { value: r, text: roleLabel(r) }))); role.value = u ? u.role : 'frontdesk'; role.disabled = !!u && u.username === meName;
    const pw = el('input', { type: 'text', placeholder: 'Leave empty to generate one', autocomplete: 'off' }), err = el('div', { class: 'err' });
    modal({ title: isNew ? 'Add staff' : 'Edit staff', body: el('div', {}, field('Full name', name), field('Username', uname, isNew ? 'Lowercase letters, digits, . _ -' : null),
      field('Department', role), isNew && field('Initial password (optional)', pw, '10+ characters with an uppercase letter and a digit'), err),
      actions: [{ label: 'Cancel' }, { label: isNew ? 'Create account' : 'Save', kind: 'primary', onClick: async () => {
        err.textContent = '';
        try {
          if (isNew) { const r = await api('POST', '/admin/users', { username: uname.value, display_name: name.value, role: role.value, password: pw.value || undefined }); bust('/admin/'); load(); tempPassword('Account created', r.username, r.temporary_password); }
          else { await api('PATCH', '/admin/users/' + u.username, { display_name: name.value, role: role.value }); bust('/admin/'); load(); toast('Saved'); }
        } catch (ex) { err.textContent = ex.message; return false; }
      } }] });
  }
  $('#top-actions').append(el('button', { class: 'btn primary', type: 'button', onclick: () => staffForm(null) }, ico('plus'), 'Add staff'));
  search.addEventListener('input', debounce(() => { q = search.value.trim(); rows(false); }, 120));
  sel.addEventListener('change', () => { dept = sel.value; rows(); });
  root.replaceChildren(el('div', { class: 'toolbar' }, el('div', { class: 'search' }, ico('search'), search), sel),
    el('div', { class: 'tbl-wrap' }, el('table', { class: 'tbl' }, el('thead', {}, el('tr', {}, ['Staff', 'Department', 'Status', 'Password', ''].map(h => el('th', { text: h })))), tbody)));
  const hit = peek('/admin/users'); if (hit) { users = hit; rows(); } else tbody.replaceChildren(el('tr', {}, el('td', { colspan: 5 }, skeleton(3))));
  function load() { return get('/admin/users', 0).then(v => { if (!stale()) { users = v; rows(!hit); } }).catch(e => { if (!stale()) failed(root, e, () => viewStaff(root, stale)); }); }
  load();
}

function viewLedger(root, stale) {
  const result = el('span'), tbody = el('tbody');
  const verify = el('button', { class: 'btn primary', type: 'button' }, ico('shield'), 'Verify full chain');
  verify.addEventListener('click', () => busy(verify, async () => {
    try { const v = await api('GET', '/ledger/verify'); result.replaceChildren(v.valid ? chip(`Intact · ${v.blocks} blocks`, 'ok') : chip(`Broken at block ${v.first_invalid_block}`, 'bad')); }
    catch (e) { toast(e.message, 'bad'); }
  }));
  root.replaceChildren(el('div', { class: 'toolbar' }, verify, result, el('span', { class: 'spacer' }), el('span', { class: 'muted sm', text: 'Latest 100 entries · each entry is chained to the one before it' })),
    el('div', { class: 'tbl-wrap' }, el('table', { class: 'tbl' }, el('thead', {}, el('tr', {}, ['#', 'Time', 'Who', 'Action', 'Record'].map(h => el('th', { text: h })))), tbody)));
  const draw = list => tbody.replaceChildren(...list.map((r, i) => el('tr', { style: { '--i': Math.min(i, 14) } },
    el('td', { class: 'mono', text: r.idx }), el('td', { class: 'sm', text: fdt(r.ts) }), el('td', { class: 'mono sm', text: r.actor }), el('td', { text: r.action }), el('td', { class: 'mono sm', text: r.ref || '' }))));
  const hit = peek('/ledger?limit=100'); if (hit) draw(hit); else tbody.replaceChildren(el('tr', {}, el('td', { colspan: 5 }, skeleton(3))));
  get('/ledger?limit=100', 0).then(v => { if (!stale()) draw(v); }).catch(e => { if (!stale()) failed(root, e); });
}

function viewLicence(root, stale) {
  const lic = el('textarea', { placeholder: 'Paste the licence key you received from your vendor', 'aria-label': 'Licence key' }), rev = el('textarea', { placeholder: 'Paste a signed revocation list', 'aria-label': 'Revocation list' });
  const status = el('div');
  const draw = l => fill(status, el('div', { class: 'row' }, chip(({ active: 'Subscription active', grace: 'Grace period', expired: 'Expired', revoked: 'Revoked', none: 'No licence' })[l.state] || l.state, l.state === 'active' ? 'ok' : l.state === 'grace' ? 'warn' : 'bad'),
    el('span', { class: 'muted', text: l.message || '' })),
    l.hospital && el('div', { class: 'list', style: { 'margin-top': '10px' } },
      [['Hospital', l.hospital], ['Plan', l.plan], ['Expires', l.expires], ['Days left', l.days_left]].map(([k, v]) => v != null && el('div', { class: 'li' }, el('span', { class: 'muted', style: { width: '90px' }, text: k }), el('b', { text: String(v) })))));
  const load = () => get('/license', 0).then(v => { if (!stale()) { S.license = v; draw(v); } }).catch(e => { if (!stale()) failed(root, e, load); });
  const inst = el('button', { class: 'btn primary', type: 'button' }, 'Install licence');
  inst.addEventListener('click', () => busy(inst, async () => { try { S.license = await api('POST', '/license', { license: lic.value.trim() }); bust('/admin/'); draw(S.license); lic.value = ''; toast('Licence installed'); } catch (e) { toast(e.message, 'bad'); } }));
  const revBtn = el('button', { class: 'btn', type: 'button' }, 'Install revocation list');
  revBtn.addEventListener('click', () => busy(revBtn, async () => { try { const r = await api('POST', '/license/revocations', { revocations: rev.value.trim() }); bust('/admin/'); rev.value = ''; toast(`Revocation list installed (${r.revoked_count} revoked)`); load(); } catch (e) { toast(e.message, 'bad'); } }));
  root.replaceChildren(el('div', { class: 'card' }, el('div', { class: 'card-h' }, el('h3', { text: 'Subscription' })), status),
    el('div', { class: 'card' }, el('div', { class: 'card-h' }, el('h3', { text: 'Install or renew licence' })), lic, el('div', { style: { 'margin-top': '12px' } }, inst)),
    el('details', { class: 'card' }, el('summary', { style: { cursor: 'pointer', 'font-weight': '600' }, text: 'Revocation list (advanced)' }), el('div', { style: { 'margin-top': '12px' } }, rev, el('div', { style: { 'margin-top': '12px' } }, revBtn))));
  if (S.license) draw(S.license); else status.append(skeleton(1));
  load();
}

/* ======================= DEPARTMENT VIEWS ======================= */
/* ======================= DASHBOARD (every role) ======================= */
const RISK = { Red: ['Critical', 'red'], Orange: ['High', 'orange'], Yellow: ['Medium', 'yellow'], Green: ['Low', 'green'] };
const bandChip = b => chip((RISK[b] || [b, ''])[0], (RISK[b] || [b, ''])[1]);
const bandLong = b => ({ Red: 'Red Band (Critical)', Orange: 'Orange Band (High)', Yellow: 'Yellow Band (Moderate)', Green: 'Green Band (Routine)' })[b] || b;
const bandColor = b => ({ Red: 'var(--rose4)', Orange: 'var(--or4)', Yellow: 'var(--am4)', Green: 'var(--em4)' })[b] || 'inherit';
function stat2({ label, value, sub, tone = 'sky', icon, i = 0, subTone = '' }) {
  const n = el('div', { class: 'n ' + tone }, typeof value === 'number' ? '0' : value);
  if (typeof value === 'number') countUp(n, value);
  return el('div', { class: 'stat', style: { '--i': i } }, el('div', {}, el('div', { class: 'l', text: label }), n, sub && el('div', { class: 's ' + subTone, text: sub })), el('div', { class: 'tile ' + tone }, ico(icon)));
}
const snippet = p => p.diagnosis || p.symptoms || p.triage_rationale || '';

function viewDashboard(root, stale) {
  const isAdmin = can('hod_admin'), canFiles = can('radiology', 'lab', 'doctor', 'hod_admin'), canOpd = can('doctor', 'hod_admin');
  let list = [], sel = null, dSeq = 0, last = '';
  const stats = el('div', { class: 'grid c4' }), strip = isAdmin ? el('div', { class: 'grid c4', style: { 'margin-top': '16px' } }) : null;
  const qBox = el('div', { class: 'panel' }), dBox = el('div', { class: 'panel' });
  fill(root, stats, strip, el('div', { class: 'split' }, qBox, dBox));
  const today = new Date().toISOString().slice(0, 10);

  function drawStats() {
    const urgent = list.filter(p => p.triage_band === 'Red' || p.triage_band === 'Orange').length;
    fill(stats,
      stat2({ label: 'Registered Today', value: list.filter(p => (p.created_at || '').slice(0, 10) === today).length, sub: `${list.length} patients on record`, tone: 'sky', icon: 'users', i: 0 }),
      stat2({ label: 'High-Risk Triage Cases', value: urgent, sub: 'Requires immediate attention', tone: 'rose', icon: 'alert', i: 1, subTone: 'rose' }),
      stat2({ label: 'Awaiting Care & Dispensing', value: list.filter(p => p.status !== 'Dispensed').length, sub: 'In active queue', tone: 'amber', icon: 'clock', i: 2 }),
      stat2({ label: 'Pharmacy Dispensed', value: list.filter(p => p.status === 'Dispensed').length, sub: 'Completed orders', tone: 'em', icon: 'pill', i: 3, subTone: 'em' }));
  }
  function drawQueue() {
    const waiting = list.filter(p => p.status !== 'Dispensed').length;
    fill(qBox, el('div', { class: 'queue-h' }, el('h3', { text: 'Active Patient Queue' }), chip(`${waiting} Waiting`, 'plain')),
      list.length ? list.slice(0, 12).map((p, i) => el('button', { class: 'qcard' + (p.masked_id === sel ? ' on' : ''), type: 'button', dataset: { id: p.masked_id }, style: { '--i': Math.min(i, 10) } },
        el('div', { class: 't' }, el('b', { text: pname(p) }), bandChip(p.triage_band)), el('p', { text: snippet(p) }),
        el('div', { class: 'f' }, el('span', { text: `ID: ${p.masked_id} • ${p.gender}, ${p.age}y` }), el('span', { text: 'Select' }))))
        : empty('No patients yet', can('frontdesk', 'hod_admin') ? 'Register the first patient to start the queue.' : 'Patients registered at the front desk appear here.'));
  }
  qBox.addEventListener('click', e => {
    const c = e.target.closest('.qcard'); if (!c) return;
    sel = c.dataset.id; qBox.querySelectorAll('.qcard').forEach(x => x.classList.toggle('on', x === c)); drawDetail();
  });
  async function drawDetail() {
    if (!sel) { fill(dBox, empty('No patient selected', 'Choose a patient from the queue.')); return; }
    const id = sel, seq = ++dSeq;
    if (!peek('/patients/' + id)) fill(dBox, skeleton(3));
    try {
      const [p, atts] = await Promise.all([get('/patients/' + id, 15000), canFiles ? get(`/patients/${id}/attachments`, 15000) : []]);
      if (stale() || seq !== dSeq) return;
      const lv = el('b', { text: 'Verifying audit ledger…', style: { color: 'var(--s400)' } });
      get('/ledger/verify', 60000).then(v => { lv.textContent = v.valid ? `SHA-256 Ledger Hash Verified · ${v.blocks} blocks` : 'Ledger verification FAILED: contact the administrator'; lv.style.color = v.valid ? 'var(--em4)' : 'var(--rose4)'; }).catch(() => { lv.textContent = 'Ledger status unavailable'; });
      const note = canOpd ? p.notes : p.symptoms;
      fill(dBox,
        el('div', { class: 'pt-head' },
          el('div', {}, el('div', { class: 'row nowrap' }, el('h3', { text: pname(p) }), el('span', { class: 'id-chip', text: p.masked_id })),
            el('div', { class: 'muted sm', style: { 'margin-top': '4px' }, text: `Registered: ${fdt(p.created_at)}${p.phone ? ' | Phone: ' + pphone(p.phone) : ''}` })),
          canOpd ? el('button', { class: 'btn primary', type: 'button', onclick: () => { S.rxPatient = id; go('prescription'); } }, 'Open Prescription Editor')
                 : el('button', { class: 'btn primary', type: 'button', onclick: () => openPatient(id, () => { bust('/patients'); load(); }) }, 'Open Record')),
        el('div', { class: 'g2' },
          el('div', { class: 'kv-card' }, el('div', { class: 'k', text: 'Primary Diagnosis' }), el('div', { class: 'v sky', text: canOpd ? (p.diagnosis || 'Not yet recorded') : 'Restricted to doctors' }),
            note && el('div', { class: 'quote', text: `"${note}"` })),
          el('div', { class: 'kv-card' }, el('div', { class: 'k', text: 'Triage Priority Classification' }), el('div', { class: 'v', style: { color: bandColor(p.triage_band) }, text: bandLong(p.triage_band) }),
            el('div', { class: 'sm muted', style: { margin: '8px 0 14px' }, text: p.triage_rationale }),
            el('div', { class: 'foot-line', style: { margin: 0, 'padding-top': '10px' } }, el('span', {}, 'Pharmacy: ', el('b', { text: p.status === 'Dispensed' ? 'Dispensed' : 'Pending Dispensation', style: { color: p.status === 'Dispensed' ? 'var(--em4)' : 'var(--am4)' } }))))),
        canFiles && el('div', { style: { 'margin-top': '20px' } }, el('div', { class: 'sec-t', text: `Attached File & X-Ray Reports (${atts.length})` }),
          atts.length ? el('div', { class: 'files' }, atts.map(a => el('div', { class: 'file' }, el('span', { class: 'ic' }, ico('fileSig')), el('div', {}, el('b', { text: a.filename }), el('small', { text: fdt(a.created_at) })),
            el('button', { class: 'btn sm', type: 'button', onclick: e => busy(e.currentTarget, () => download('/attachments/' + a.id, a.filename).catch(x => toast(x.message, 'bad'))) }, 'View'))))
            : el('div', { class: 'muted sm', style: { 'margin-top': '8px' }, text: 'No files attached yet.' })),
        el('div', { class: 'foot-line' }, lv, el('span', { text: `Hospital ID: ${S.me.tenant === 'default' ? 'PULSEMEX-LOCAL' : S.me.tenant}` })));
    } catch (e) { if (!stale() && seq === dSeq && e.status !== 401) fill(dBox, empty('Could not load this patient', e.message)); }
  }
  function apply(v) {
    const sig = JSON.stringify(v); if (sig === last) return; last = sig;
    list = v; drawStats(); drawQueue();
    if (!sel || !list.some(p => p.masked_id === sel)) sel = list[0] ? list[0].masked_id : null;
    drawDetail();
  }
  const hit = peek('/patients?limit=200'); if (hit) apply(hit); else { fill(stats, skeleton(1)); fill(qBox, skeleton(4)); fill(dBox, skeleton(3)); }
  function load() { return get('/patients?limit=200', 0).then(v => { if (!stale()) apply(v); }).catch(e => { if (!stale() && e.status !== 401) failed(root, e, () => viewDashboard(root, stale)); }); }
  load();
  if (isAdmin) get('/admin/overview', 20000).then(o => {
    if (stale()) return;
    const lic = o.license || {}, lt = { active: 'Active', grace: 'Grace period', expired: 'Expired', revoked: 'Revoked', none: 'No licence' }[lic.state] || lic.state;
    fill(strip,
      stat2({ label: 'Active Staff', value: o.departments.reduce((a, d) => a + d.staff_active, 0), sub: `${o.departments.length - 1} departments + admin`, tone: 'sky', icon: 'users', i: 0 }),
      stat2({ label: 'Low-Stock Medicines', value: o.stock.low, sub: `${o.stock.items} items tracked`, tone: o.stock.low ? 'amber' : 'em', icon: 'pkg', i: 1 }),
      stat2({ label: 'Expired Medicines', value: o.stock.expired, sub: o.stock.expired ? 'Remove from circulation' : 'None expired', tone: o.stock.expired ? 'rose' : 'em', icon: 'alert', i: 2, subTone: o.stock.expired ? 'rose' : 'em' }),
      stat2({ label: 'Subscription', value: lt, sub: lic.expires ? `Expires ${lic.expires}` : (lic.message || ''), tone: lic.state === 'active' ? 'em' : 'amber', icon: 'key', i: 3 }));
  }).catch(() => {});
}

/* ======================= PATIENT RECORDS ======================= */
function viewPatients(root, stale) {
  const canReg = can('frontdesk', 'hod_admin'), canOpd = can('doctor', 'hod_admin'), canDx = can('radiology', 'lab');
  let all = [], q = '', band = '', limit = 200, flashId = null;
  const search = el('input', { placeholder: 'Search by ID or name…', 'aria-label': 'Search patients' });
  const chips = [['All', ''], ['Critical', 'Red'], ['High', 'Orange'], ['Medium', 'Yellow'], ['Low', 'Green']].map(([t, b]) => el('button', { class: 'btn sm' + (b === '' ? ' primary' : ''), type: 'button', dataset: { band: b } }, t));
  const tbody = el('tbody'), more = el('div', { class: 'row', style: { 'justify-content': 'center', 'margin-top': '12px' } });
  const heads = ['Patient Name / ID', 'Age / Gender', 'Risk Priority', canDx ? 'Symptoms' : 'Diagnosis', 'Pharmacy', 'Actions'];
  function dxCell(p) {
    if (canOpd) return p.diagnosis ? el('a', { class: 'dx', text: p.diagnosis }) : el('span', { class: 'muted', text: 'Not recorded' });
    if (canDx) return el('span', { class: 'sm', text: (p.symptoms || '—').slice(0, 70) });
    return el('span', { class: 'muted', text: 'Restricted' });
  }
  function rows(anim = true) {
    const ql = q.toLowerCase();
    const list = all.filter(p => (!band || p.triage_band === band) && (!ql || p.masked_id.toLowerCase().includes(ql) || (p.name || '').toLowerCase().includes(ql)));
    tbody.className = anim ? '' : 'noanim';
    if (!list.length) { tbody.replaceChildren(el('tr', {}, el('td', { colspan: heads.length }, empty(all.length ? 'No matches' : 'No patients yet', canReg && !all.length ? 'Press N to register the first patient.' : 'Try a different search or filter.')))); fill(more); return; }
    tbody.replaceChildren(...list.slice(0, limit).map((p, i) => el('tr', { class: 'click' + (p.masked_id === flashId ? ' flash' : ''), dataset: { id: p.masked_id }, style: { '--i': Math.min(i, 14) } },
      el('td', {}, el('div', { class: 'row nowrap', style: { gap: '6px' } }, el('b', { text: pname(p) }), p.pii_masked && !S.mask && ico('lock')), el('span', { class: 'sub mono', text: p.masked_id })),
      el('td', { text: `${p.age} Yrs / ${p.gender}` }), el('td', {}, bandChip(p.triage_band)), el('td', {}, dxCell(p)),
      el('td', { class: p.status === 'Dispensed' ? '' : 'muted', text: p.status === 'Dispensed' ? 'Dispensed' : 'Pending Dispensation' }),
      el('td', { class: 'act' }, el('button', { class: 'btn soft sm', type: 'button', dataset: { act: canOpd ? 'opd' : 'open' } }, canOpd ? 'Open OPD' : 'Open')))));
    fill(more, list.length > limit && el('button', { class: 'btn', type: 'button', onclick: () => { limit += 300; rows(false); } }, `Show ${Math.min(300, list.length - limit)} more of ${list.length - limit}`));
  }
  tbody.addEventListener('click', e => {
    const tr = e.target.closest('tr[data-id]'); if (!tr) return; const id = tr.dataset.id;
    if (e.target.closest('[data-act=opd]')) { S.rxPatient = id; go('prescription'); } else openPatient(id, () => load(false));
  });
  search.addEventListener('input', debounce(() => { q = search.value.trim(); rows(false); }, 120));
  chips.forEach(c => c.addEventListener('click', () => { band = c.dataset.band; chips.forEach(x => x.classList.toggle('primary', x === c)); rows(); }));
  add($('#top-actions'), [el('button', { class: 'btn ghost', type: 'button', onclick: e => busy(e.currentTarget, () => download('/exports/patients.xlsx', 'pulsemex_patients.xlsx').catch(x => toast(x.message, 'bad'))) }, ico('sheet'), 'Export Excel'),
    canReg && el('button', { class: 'btn primary', type: 'button', onclick: () => openRegister(id => { flashId = id; load(false); }) }, ico('plus'), 'Register New Patient ', el('span', { class: 'kbd', text: 'N' }))]);
  fill(root, el('div', { class: 'toolbar' }, el('div', { class: 'search' }, ico('search'), search), el('div', { class: 'row' }, chips)),
    el('div', { class: 'tbl-wrap' }, el('table', { class: 'tbl' }, el('thead', {}, el('tr', {}, heads.map(h => el('th', { text: h })))), tbody)), more);
  const hit = peek('/patients?limit=200'); if (hit) { all = hit; rows(); } else tbody.replaceChildren(el('tr', {}, el('td', { colspan: heads.length }, skeleton(4))));
  function load(anim) { return get('/patients?limit=200', 0).then(v => { if (!stale()) { all = v; rows(anim !== false && !hit); } }).catch(e => { if (!stale() && e.status !== 401) failed(root, e, () => viewPatients(root, stale)); }); }
  load();
}

function openRegister(done) {
  const name = el('input', { autocomplete: 'off', placeholder: 'Full name' }), age = el('input', { type: 'number', min: 0, max: 120, inputmode: 'numeric' });
  const gender = el('select', {}, ['Male', 'Female', 'Other'].map(g => el('option', { value: g, text: g })));
  const phone = el('input', { type: 'tel', placeholder: '+91 …' }), symptoms = el('textarea', { placeholder: 'e.g. chest pain, fever for two days, fracture after a fall…' });
  const vit = { spo2: el('input', { type: 'number', placeholder: 'SpO₂ %' }), pulse: el('input', { type: 'number', placeholder: 'Pulse' }), sbp: el('input', { type: 'number', placeholder: 'Systolic BP' }), temp_f: el('input', { type: 'number', step: '0.1', placeholder: 'Temp °F' }) };
  const prev = el('div', { class: 'card', style: { background: 'var(--surface-2)', 'box-shadow': 'none', 'margin-bottom': '14px' } }, el('span', { class: 'muted sm', text: 'Triage suggestion appears as you type.' }));
  const err = el('div', { class: 'err' });
  const vitals = () => { const o = {}; for (const k in vit) if (vit[k].value !== '') o[k] = Number(vit[k].value); return o; };
  let seq = 0;
  const calc = debounce(async () => {
    const id = ++seq;
    if (!symptoms.value.trim() && !Object.keys(vitals()).length) return;
    try {
      const t = await api('POST', '/triage/preview', { symptoms: symptoms.value, age: age.value === '' ? undefined : Number(age.value), vitals: vitals() });
      if (id !== seq) return;
      prev.replaceChildren(el('div', { class: 'row' }, bandChip(t.band), el('b', { text: 'Suggested triage' })), el('div', { class: 'sm', style: { margin: '6px 0' }, text: t.rationale }),
        el('div', { class: 'row', style: { gap: '6px', 'margin-bottom': '6px' } }, t.flags.slice(0, 5).map(f => chip(f, 'plain'))),
        el('div', { class: 'hint', text: 'Decision support only. A clinician confirms the final band.' }));
    } catch (e) { /* preview is optional */ }
  }, 280);
  [symptoms, age, ...Object.values(vit)].forEach(i => i.addEventListener('input', calc));
  modal({ title: 'Register patient', body: el('div', {}, field('Full name', name), el('div', { class: 'g3' }, field('Age', age), field('Sex', gender), field('Phone', phone)),
    field('Symptoms / complaint', symptoms), el('details', { style: { margin: '0 0 14px' } }, el('summary', { class: 'muted', style: { cursor: 'pointer' }, text: 'Vitals (optional)' }), el('div', { class: 'g4', style: { 'margin-top': '10px' } }, Object.values(vit).map(i => field('', i)))), prev, err),
    actions: [{ label: 'Cancel' }, { label: 'Register', kind: 'primary', onClick: async () => {
      err.textContent = '';
      if (!name.value.trim()) { err.textContent = 'Enter the patient name.'; name.focus(); return false; }
      const a = Number(age.value);
      if (age.value === '' || !Number.isInteger(a) || a < 0 || a > 120) { err.textContent = 'Enter a valid age (0–120).'; age.focus(); return false; }
      try {
        const r = await api('POST', '/patients', { name: name.value.trim(), age: a, gender: gender.value, phone: phone.value.trim(), symptoms: symptoms.value.trim(), vitals: vitals() });
        bust('/patients'); bust('/admin/'); toast(`Registered ${r.patient.masked_id} · ${r.triage.band}`); done && done(r.patient.masked_id);
      } catch (e) { err.textContent = e.message; return false; }
    } }] });
}

function kv(label, value) { return el('div', { class: 'li' }, el('span', { class: 'muted', style: { width: '120px', flex: 'none' }, text: label }), el('span', { style: { 'white-space': 'pre-wrap' }, text: value || '—' })); }
async function openPatient(id, changed) {
  const d = drawer({ title: el('div', { class: 'row' }, el('h2', { class: 'mono', text: id })), body: skeleton(5) });
  const role = S.me.role, want = (...r) => r.includes(role);
  const fetchAll = () => Promise.all([
    api('GET', `/patients/${id}`),
    want('radiology', 'lab', 'doctor', 'hod_admin') ? api('GET', `/patients/${id}/reports`) : [],
    want('radiology', 'lab', 'doctor', 'hod_admin') ? api('GET', `/patients/${id}/attachments`) : [],
    want('pharmacy', 'hod_admin') ? get('/pharmacy/stock', 10000) : [],
  ]);
  let cards = {};
  // After an action only the affected cards are swapped, so text typed into other sections is never lost.
  const R = (...keys) => async () => {
    bust('/patients'); bust('/admin/'); if (changed) changed();
    try { const fresh = build(await fetchAll()); for (const k of keys) if (cards[k] && fresh[k]) { cards[k].replaceWith(fresh[k]); cards[k] = fresh[k]; } }
    catch (e) { if (e.status !== 401) toast(e.message, 'bad'); }
  };
  const build = ([p, reports, atts, stock]) => {
    const c = { header: secHeader(p) };
    if (want('radiology', 'lab', 'doctor', 'hod_admin')) c.info = secInfo(p);
    if (want('doctor', 'hod_admin')) { c.clinical = secClinical(p, id, R('clinical', 'info', 'meds', 'header')); c.override = secOverride(p, id, R('override', 'header', 'info')); }
    if (want('pharmacy', 'doctor', 'hod_admin')) c.meds = secMeds(p, id, stock, R('meds', 'header', 'info'));
    if (want('radiology', 'lab', 'doctor', 'hod_admin')) { c.reports = secReports(reports, id, R('reports')); c.attachments = secAttachments(atts, id, R('attachments')); }
    if (want('doctor', 'hod_admin')) c.integrity = secIntegrity(id);
    return c;
  };
  const load = async () => {
    try { cards = build(await fetchAll()); d.body.replaceChildren(...Object.values(cards)); }
    catch (e) { if (e.status !== 401) failed(d.body, e, load); }
  };
  load();
}
function secHeader(p) {
  const unmask = p.pii_masked && el('button', { class: 'btn sm', type: 'button', onclick: () => {
    const reason = el('textarea', { placeholder: 'Why do you need the identity? (min. 10 characters)' }), out = el('div'), err = el('div', { class: 'err' });
    modal({ title: 'Reveal patient identity', body: el('div', {}, el('p', { class: 'muted', text: 'This is recorded in the audit ledger with your name and reason.' }), field('Reason', reason), err, out),
      actions: [{ label: 'Close' }, { label: 'Reveal', kind: 'primary', keepOpen: true, onClick: async () => {
        err.textContent = '';
        try { const r = await api('POST', `/patients/${p.masked_id}/unmask`, { reason: reason.value }); out.replaceChildren(el('div', { class: 'pw-box', style: { 'font-size': '1rem' } }, el('div', {}, el('b', { text: r.name }), el('div', { class: 'muted', text: r.phone || 'No phone on file' })))); }
        catch (e) { err.textContent = e.message; }
        return false;
      } }] });
  } }, ico('eye'), 'Reveal identity');
  return el('div', { class: 'card' }, el('div', { class: 'row' }, bandChip(p.triage_band), chip(p.status, p.status === 'Dispensed' ? 'ok' : 'plain'), p.triage_source === 'clinician' && chip('Clinician set', 'plain')),
    el('h3', { style: { margin: '12px 0 2px' }, text: pname(p) }), el('div', { class: 'muted', text: `${p.age} yrs · ${p.gender} · registered ${ago(p.created_at)}${p.phone ? ' · ' + pphone(p.phone) : ''}` }),
    el('p', { class: 'sm', style: { margin: '10px 0 0' }, text: p.triage_rationale }), unmask && el('div', { style: { 'margin-top': '12px' } }, unmask));
}
function secInfo(p) {
  const rows = [kv('Symptoms', p.symptoms)];
  if (can('doctor', 'hod_admin')) rows.push(kv('Diagnosis', p.diagnosis), kv('Triage flags', (p.triage_flags || []).join('\n')), kv('Vitals', Object.entries(p.vitals || {}).map(([k, v]) => `${k}: ${v}`).join('  ')));
  if (can('radiology')) rows.push(kv('X-ray orders', p.xrays));
  if (can('lab')) rows.push(kv('Lab orders', p.lab_tests));
  return el('div', { class: 'card' }, el('div', { class: 'card-h' }, el('h3', { text: 'Clinical summary' })), el('div', { class: 'list' }, rows));
}
function secClinical(p, id, refresh) {
  const diag = el('input', { value: p.diagnosis || '', placeholder: 'Primary diagnosis' }), notes = el('textarea', { value: p.notes || '' }), orders = el('input', { value: p.lab_tests || '', placeholder: 'e.g. CBC, LFT' }), xr = el('input', { value: p.xrays || '', placeholder: 'e.g. X-ray left tibia' }), adv = el('textarea', { value: p.other_advice || '' });
  const v = p.vitals || {}, vit = { spo2: el('input', { type: 'number', value: v.spo2 ?? '', placeholder: 'SpO₂' }), pulse: el('input', { type: 'number', value: v.pulse ?? '', placeholder: 'Pulse' }), sbp: el('input', { type: 'number', value: v.sbp ?? '', placeholder: 'Systolic' }), temp_f: el('input', { type: 'number', step: '0.1', value: v.temp_f ?? '', placeholder: 'Temp °F' }) };
  const meds = el('div');
  const medRow = (m = {}) => { const r = el('div', { class: 'g3', style: { 'margin-bottom': '8px' } }, el('input', { value: m.name || '', placeholder: 'Medicine', dataset: { k: 'name' } }), el('input', { value: m.dosage || '', placeholder: 'Dosage', dataset: { k: 'dosage' } }),
    el('div', { class: 'row', style: { 'flex-wrap': 'nowrap' } }, el('input', { value: m.duration || '', placeholder: 'Duration', dataset: { k: 'duration' } }), el('button', { class: 'btn ghost sm', type: 'button', 'aria-label': 'Remove medicine', onclick: () => r.remove() }, ico('x')))); return r; };
  (p.medicines || []).forEach(m => meds.append(medRow(m)));
  const save = el('button', { class: 'btn primary', type: 'button' }, 'Save clinical record');
  save.addEventListener('click', () => busy(save, async () => {
    const medicines = [...meds.children].map(r => ({ name: r.querySelector('[data-k=name]').value.trim(), dosage: r.querySelector('[data-k=dosage]').value.trim(), duration: r.querySelector('[data-k=duration]').value.trim(), notes: '' })).filter(m => m.name);
    const vitals = {}; for (const k in vit) if (vit[k].value !== '') vitals[k] = Number(vit[k].value);
    try { await api('PATCH', `/patients/${id}/clinical`, { diagnosis: diag.value.trim(), notes: notes.value, lab_tests: orders.value, xrays: xr.value, other_advice: adv.value, vitals, medicines }); toast('Clinical record saved'); refresh(); }
    catch (e) { toast(e.message, 'bad'); }
  }));
  return el('div', { class: 'card' }, el('div', { class: 'card-h' }, el('h3', { text: 'Clinical record' })), field('Symptoms (from registration)', el('div', { class: 'sm', text: p.symptoms || '—' })), field('Primary diagnosis', diag), field('Doctor notes', notes),
    el('div', { class: 'g4' }, Object.values(vit).map(i => field('', i))), el('div', { class: 'g2' }, field('Lab orders', orders), field('X-ray orders', xr)),
    field('Medicines', el('div', {}, meds, el('button', { class: 'btn sm', type: 'button', onclick: () => meds.append(medRow()) }, ico('plus'), 'Add medicine'))), field('Other advice', adv), save);
}
function secOverride(p, id, refresh) {
  const band = el('select', {}, ['Red', 'Orange', 'Yellow', 'Green'].map(b => el('option', { value: b, text: b }))); band.value = p.triage_band;
  const reason = el('input', { placeholder: 'Reason for override (min. 10 characters)' }), btn = el('button', { class: 'btn', type: 'button' }, 'Apply override');
  btn.addEventListener('click', () => busy(btn, async () => {
    if (band.value === p.triage_band) { toast('Choose a different band', 'bad'); return; }
    if (reason.value.trim().length < 10) { toast('Add a reason (at least 10 characters)', 'bad'); reason.focus(); return; }
    if (p.triage_band === 'Red' && !(await confirmBox('Lower a Red band?', 'Red is life-threatening. Confirm you have assessed the patient.', 'Yes, lower it', 'danger'))) return;
    try { await api('POST', `/patients/${id}/triage-override`, { band: band.value, reason: reason.value }); toast('Triage updated'); refresh(); } catch (e) { toast(e.message, 'bad'); }
  }));
  return el('div', { class: 'card' }, el('div', { class: 'card-h' }, el('h3', { text: 'Triage override' }), el('span', { class: 'hint', text: 'Logged in the audit ledger' })), el('div', { class: 'g2' }, field('New band', band), field('Reason', reason)), btn);
}
function secMeds(p, id, stock, refresh) {
  const meds = p.medicines || [], card = el('div', { class: 'card' }, el('div', { class: 'card-h' }, el('h3', { text: 'Prescription' })),
    meds.length ? el('div', { class: 'list' }, meds.map(m => el('div', { class: 'li' }, el('b', { text: m.name }), el('span', { class: 'muted', text: [m.dosage, m.duration].filter(Boolean).join(' · ') })))) : empty('No medicines prescribed', ''));
  if (!can('pharmacy', 'hod_admin') || !meds.length) return card;
  const avail = stock.filter(s => !s.expired && s.stock_qty > 0), lines = el('div');
  const line = (m) => {
    const sel = el('select', {}, el('option', { value: '', text: 'Choose medicine…' }), avail.map(s => el('option', { value: s.item_id, text: `${s.medicine_name} (${s.stock_qty} left)` })));
    if (m) { const hit = avail.find(s => s.medicine_name.toLowerCase().includes(m.name.toLowerCase().split(' ')[0])); if (hit) sel.value = hit.item_id; }
    const qty = el('input', { type: 'number', min: 1, value: 1, style: { width: '84px' }, 'aria-label': 'Quantity' });
    const r = el('div', { class: 'row', style: { 'margin-bottom': '8px', 'flex-wrap': 'nowrap' } }, sel, qty, el('button', { class: 'btn ghost sm', type: 'button', 'aria-label': 'Remove line', onclick: () => r.remove() }, ico('x')));
    r.sel = sel; r.qty = qty; return r;
  };
  meds.forEach(m => lines.append(line(m)));
  const go = el('button', { class: 'btn primary', type: 'button' }, ico('pill'), p.status === 'Dispensed' ? 'Dispense again' : 'Dispense');
  go.addEventListener('click', () => busy(go, async () => {
    const items = [...lines.children].filter(r => r.sel.value).map(r => ({ item_id: r.sel.value, qty: parseInt(r.qty.value, 10) }));
    if (!items.length) { toast('Choose at least one medicine', 'bad'); return; }
    try { await api('POST', '/pharmacy/dispense', { patient_id: id, items }); bust('/pharmacy'); toast('Dispensed'); refresh(); } catch (e) { toast(e.message, 'bad'); }
  }));
  card.append(el('div', { class: 'divider', style: { height: '1px', background: 'var(--line)', margin: '14px 0' } }), el('b', { text: 'Dispense from stock' }), el('div', { style: { margin: '10px 0' } }, lines),
    el('div', { class: 'row' }, el('button', { class: 'btn sm', type: 'button', onclick: () => lines.append(line(null)) }, ico('plus'), 'Add line'), go));
  return card;
}
function secReports(reports, id, refresh) {
  const kinds = can('radiology') ? ['xray'] : can('lab') ? ['lab'] : ['xray', 'lab'];
  const kind = el('select', {}, kinds.map(k => el('option', { value: k, text: k === 'xray' ? 'X-ray report' : 'Lab report' }))), text = el('textarea', { placeholder: 'Findings…' });
  const add = el('button', { class: 'btn primary', type: 'button' }, 'Add report');
  add.addEventListener('click', () => busy(add, async () => { try { await api('POST', `/patients/${id}/reports`, { kind: kind.value, text: text.value }); toast('Report filed'); refresh(); } catch (e) { toast(e.message, 'bad'); } }));
  const list = reports.length ? el('div', { class: 'list' }, reports.map(r => el('div', { class: 'li', style: { 'align-items': 'flex-start' } }, chip(r.kind === 'xray' ? 'X-ray' : 'Lab', 'plain'), el('div', {}, el('div', { style: { 'white-space': 'pre-wrap' }, text: r.text }), el('div', { class: 'muted sm', text: `${r.created_by} · ${fdt(r.created_at)}` }))))) : empty('No reports yet', '');
  return el('div', { class: 'card' }, el('div', { class: 'card-h' }, el('h3', { text: 'Reports' })), list,
    can('radiology', 'lab', 'hod_admin') && el('div', { style: { 'margin-top': '14px' } }, kinds.length > 1 && field('Type', kind), field('New report', text), add));
}
function secAttachments(atts, id, refresh) {
  const kinds = can('radiology') ? ['xray', 'document'] : can('lab') ? ['lab', 'document'] : ['xray', 'lab', 'document'];
  const kind = el('select', {}, kinds.map(k => el('option', { value: k, text: k }))), file = el('input', { type: 'file', accept: 'image/png,image/jpeg,application/pdf,.dcm' });
  const up = el('button', { class: 'btn primary', type: 'button' }, ico('plus'), 'Upload');
  up.addEventListener('click', () => busy(up, async () => {
    const f = file.files[0]; if (!f) { toast('Choose a file first', 'bad'); return; }
    const type = f.type || (/\.dcm$/i.test(f.name) ? 'application/dicom' : '');
    try { await api('POST', `/patients/${id}/attachments?filename=${encodeURIComponent(f.name)}&kind=${kind.value}`, f, { headers: { 'Content-Type': type } }); toast('File uploaded'); refresh(); } catch (e) { toast(e.message, 'bad'); }
  }));
  const list = atts.length ? el('div', { class: 'list' }, atts.map(a => el('div', { class: 'li' }, chip(a.kind, 'plain'), el('div', {}, el('div', { text: a.filename }), el('div', { class: 'muted sm', text: `${(a.size_bytes / 1024).toFixed(0)} KB · ${a.created_by} · ${ago(a.created_at)}` })), el('span', { class: 'spacer' }),
    el('button', { class: 'btn sm', type: 'button', onclick: e => busy(e.currentTarget, () => download('/attachments/' + a.id, a.filename).catch(x => toast(x.message, 'bad'))) }, ico('dl'), 'Download')))) : empty('No files yet', '');
  return el('div', { class: 'card' }, el('div', { class: 'card-h' }, el('h3', { text: 'Images & documents' })), list,
    el('div', { class: 'row', style: { 'margin-top': '14px', 'align-items': 'flex-end' } }, el('div', { style: { flex: 1 } }, field('File (PNG, JPEG, PDF, DICOM · max 10 MB)', file)), el('div', { style: { width: '120px' } }, field('Type', kind)), el('div', { class: 'field' }, up)));
}
function secIntegrity(id) {
  const out = el('div'), btn = el('button', { class: 'btn', type: 'button' }, ico('shield'), 'Verify record integrity');
  btn.addEventListener('click', () => busy(btn, async () => { try { const r = await api('GET', `/patients/${id}/integrity`); out.replaceChildren(el('div', { class: 'row', style: { 'margin-top': '10px' } }, chip(r.intact ? 'Intact' : 'Changed outside the system', r.intact ? 'ok' : 'bad'), el('span', { class: 'muted sm', text: r.message }))); } catch (e) { toast(e.message, 'bad'); } }));
  return el('div', { class: 'card' }, el('div', { class: 'card-h' }, el('h3', { text: 'Audit' })), btn, out);
}

/* ---------- pharmacy stock ---------- */
function viewPharmacy(root, stale, embedded) {
  const manage = can('pharmacy', 'hod_admin'), tbody = el('tbody'), search = el('input', { placeholder: 'Search medicines…', 'aria-label': 'Search medicines' });
  let items = [], q = '';
  function rows(anim = true) {
    const ql = q.toLowerCase(), list = items.filter(s => !ql || s.medicine_name.toLowerCase().includes(ql) || s.item_id.toLowerCase().includes(ql)), max = Math.max(1, ...items.map(s => s.stock_qty));
    tbody.className = anim ? '' : 'noanim';
    if (!list.length) { tbody.replaceChildren(el('tr', {}, el('td', { colspan: 5 }, empty('No medicines', manage ? 'Add the first stock item.' : '')))); return; }
    tbody.replaceChildren(...list.map((s, i) => el('tr', { style: { '--i': Math.min(i, 14) } },
      el('td', { class: 'mono', text: s.item_id }), el('td', {}, el('b', { text: s.medicine_name })),
      el('td', {}, el('div', { class: 'row', style: { 'flex-wrap': 'nowrap' } }, el('b', { text: s.stock_qty, style: { width: '56px' } }), el('div', { class: 'meter', style: { width: '90px' } }, el('i', { style: { '--w': s.stock_qty / max, background: s.low_stock ? 'var(--orange)' : 'var(--green)' } })))),
      el('td', {}, el('span', { class: 'mono', text: s.expiry }), ' ', s.expired ? chip('Expired', 'bad') : null, s.low_stock && !s.expired ? chip('Low', 'warn') : null),
      el('td', { class: 'act' }, manage && el('button', { class: 'btn sm', type: 'button', dataset: { item: s.item_id } }, ico('edit'), 'Adjust')))));
  }
  tbody.addEventListener('click', e => { const b = e.target.closest('[data-item]'); if (!b) return; const s = items.find(x => x.item_id === b.dataset.item); if (s) adjust(s); });
  function adjust(s) {
    const delta = el('input', { type: 'number', placeholder: 'e.g. 100 or -20' }), reason = el('input', { placeholder: 'Reason (e.g. delivery received)' }), err = el('div', { class: 'err' });
    modal({ title: `Adjust ${s.medicine_name}`, body: el('div', {}, el('p', { class: 'muted', text: `Currently ${s.stock_qty} in stock.` }), field('Change (use a minus sign to remove)', delta), field('Reason', reason), err),
      actions: [{ label: 'Cancel' }, { label: 'Apply', kind: 'primary', onClick: async () => {
        err.textContent = '';
        try { await api('POST', `/pharmacy/stock/${s.item_id}/adjust`, { delta: parseInt(delta.value, 10), reason: reason.value }); bust('/pharmacy'); toast('Stock updated'); load(false); } catch (e) { err.textContent = e.message; return false; }
      } }] });
  }
  function addItem() {
    const f = { item_id: el('input', { placeholder: 'MED-105' }), medicine_name: el('input', { placeholder: 'Paracetamol 650mg' }), stock_qty: el('input', { type: 'number', min: 0, value: 0 }), expiry: el('input', { placeholder: 'MM-YYYY' }), reorder_level: el('input', { type: 'number', min: 0, value: 50 }) }, err = el('div', { class: 'err' });
    modal({ title: 'Add stock item', body: el('div', {}, el('div', { class: 'g2' }, field('Item ID', f.item_id), field('Medicine', f.medicine_name)), el('div', { class: 'g3' }, field('Quantity', f.stock_qty), field('Expiry', f.expiry), field('Reorder level', f.reorder_level)), err),
      actions: [{ label: 'Cancel' }, { label: 'Add', kind: 'primary', onClick: async () => {
        err.textContent = '';
        try { await api('POST', '/pharmacy/stock', { item_id: f.item_id.value.trim(), medicine_name: f.medicine_name.value.trim(), stock_qty: parseInt(f.stock_qty.value, 10), expiry: f.expiry.value.trim(), reorder_level: parseInt(f.reorder_level.value, 10) || 50 }); bust('/pharmacy'); toast('Item added'); load(false); } catch (e) { err.textContent = e.message; return false; }
      } }] });
  }
  const exportBtn = el('button', { class: 'btn' + (embedded ? ' sm' : ' ghost'), type: 'button', onclick: e => busy(e.currentTarget, () => download('/exports/stock.xlsx', 'pulsemex_stock.xlsx').catch(x => toast(x.message, 'bad'))) }, ico('sheet'), 'Export Excel');
  const addBtn = manage ? el('button', { class: 'btn primary' + (embedded ? ' sm' : ''), type: 'button', onclick: addItem }, ico('plus'), 'Add item') : null;
  if (!embedded) add($('#top-actions'), [exportBtn, addBtn]);
  search.addEventListener('input', debounce(() => { q = search.value.trim(); rows(false); }, 120));
  fill(root, el('div', { class: 'toolbar' }, el('div', { class: 'search' }, ico('search'), search), embedded && el('span', { class: 'spacer' }), embedded && exportBtn, embedded && addBtn),
    el('div', { class: 'tbl-wrap' }, el('table', { class: 'tbl' }, el('thead', {}, el('tr', {}, ['Item', 'Medicine', 'In stock', 'Expiry', ''].map(h => el('th', { text: h })))), tbody)));
  const hit = peek('/pharmacy/stock'); if (hit) { items = hit; rows(); } else tbody.replaceChildren(el('tr', {}, el('td', { colspan: 5 }, skeleton(3))));
  function load(anim) { return get('/pharmacy/stock', 0).then(v => { if (!stale()) { items = v; rows(anim !== false && !hit); } }).catch(e => { if (!stale()) failed(root, e, () => viewPharmacy(root, stale, embedded)); }); }
  load();
}

/* ======================= PRESCRIPTION & OPD NOTES (doctor / admin) ======================= */
let rxPrint = null;
function viewPrescription(root, stale) {
  rxPrint = null; S.dirty = false;
  let list = [], cur = null, atts = [];
  const body = el('div');
  fill(root, body);
  fill(body, skeleton(3));
  add($('#top-actions'), [el('button', { class: 'btn primary', type: 'button', onclick: () => (rxPrint ? rxPrint() : toast('Open a patient first', 'bad')) }, ico('printer'), 'Print Prescription Summary')]);
  const onKey = e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); const b = $('#rx-save'); if (b && !openStack.length) b.click(); } };
  document.addEventListener('keydown', onKey);      // global while this page is open, so Ctrl+S never falls through to "Save page"
  S.cleanup = () => document.removeEventListener('keydown', onKey);

  async function show(id) {
    fill(body, skeleton(3));
    try {
      const [p, files] = await Promise.all([api('GET', `/patients/${id}`), api('GET', `/patients/${id}/attachments`)]);
      if (stale()) return;
      cur = p; atts = files; S.rxPatient = id; S.dirty = false; build();
    } catch (e) { if (!stale() && e.status !== 401) failed(body, e, () => show(id)); }
  }
  function build() {
    const p = cur, id = p.masked_id;
    const status = el('div', { class: 'sm muted', text: 'No unsaved changes' });
    const mark = () => { if (!S.dirty) { S.dirty = true; fill(status, el('span', { class: 'dirty', text: 'Unsaved changes · Ctrl+S to save' })); } };
    const inp = (v, ph, extra) => { const i = el('input', { value: v == null ? '' : v, placeholder: ph, ...(extra || {}) }); i.addEventListener('input', mark); return i; };
    const area = (v, ph) => { const t = el('textarea', { value: v || '', placeholder: ph }); t.addEventListener('input', mark); return t; };
    const diag = inp(p.diagnosis, 'e.g. Displaced fractured tibia (left)'), notes = area(p.notes, 'Observation, examination findings, short medical summary…');
    const v = p.vitals || {}, vit = { spo2: inp(v.spo2, 'SpO₂ %', { type: 'number' }), pulse: inp(v.pulse, 'Pulse', { type: 'number' }), sbp: inp(v.sbp, 'Systolic BP', { type: 'number' }), temp_f: inp(v.temp_f, 'Temp °F', { type: 'number', step: '0.1' }) };
    const labIn = inp(p.lab_tests, 'e.g. CBC, LFT'), xrIn = inp(p.xrays, 'e.g. X-ray left tibia (lateral)'), adv = area(p.other_advice, 'Rest, follow-up date, diet, warning signs…');

    const medBody = el('tbody'), hint = el('div', { class: 'muted sm', style: { padding: '14px', 'text-align': 'center' }, text: 'No medicines added yet. Use “Add Medicine”.' });
    const syncHint = () => { hint.hidden = medBody.children.length > 0; };
    const PH = { name: 'Medicine name & dose', dosage: 'e.g. 1 tablet twice daily', duration: 'e.g. 5 days', notes: 'Special instructions' };
    const medRow = (m = {}) => {
      const tr = el('tr', {}, ['name', 'dosage', 'duration', 'notes'].map(k => el('td', {}, inp(m[k], PH[k], { dataset: { k } }))),
        el('td', { class: 'act' }, el('button', { class: 'btn ghost sm', type: 'button', 'aria-label': 'Remove medicine', onclick: () => { tr.remove(); mark(); syncHint(); } }, ico('trash'))));
      return tr;
    };
    (p.medicines || []).forEach(m => medBody.append(medRow(m))); syncHint();

    const filesBox = el('div', { class: 'inset' });
    const pick = () => {
      const f = el('input', { type: 'file', accept: 'image/png,image/jpeg,application/pdf,.dcm' });
      f.addEventListener('change', async () => {
        const file = f.files[0]; if (!file) return;
        const type = file.type || (/\.dcm$/i.test(file.name) ? 'application/dicom' : '');
        try { await api('POST', `/patients/${id}/attachments?filename=${encodeURIComponent(file.name)}&kind=document`, file, { headers: { 'Content-Type': type } }); bust('/patients'); atts = await api('GET', `/patients/${id}/attachments`); drawFiles(); toast('File uploaded'); }
        catch (e) { toast(e.message, 'bad'); }
      });
      f.click();
    };
    function drawFiles() {
      fill(filesBox, el('div', { class: 'row', style: { 'justify-content': 'space-between' } }, el('span', { class: 'sec-t', text: 'Attached Files & Diagnostic Imaging' }), el('span', { class: 'xs muted', text: `${atts.length} items linked` })),
        el('div', { class: 'files' }, atts.map(a => el('div', { class: 'file' }, el('span', { class: 'ic' }, ico(a.kind === 'xray' ? 'scan' : 'fileSig')), el('div', {}, el('b', { text: a.filename }), el('small', { text: fdt(a.created_at) })),
          el('button', { class: 'btn sm', type: 'button', onclick: e => busy(e.currentTarget, () => download('/attachments/' + a.id, a.filename).catch(x => toast(x.message, 'bad'))) }, 'View'))),
          el('button', { class: 'file add', type: 'button', onclick: pick }, ico('upload'), 'Upload File')));
    }
    drawFiles();

    const collect = () => {
      const vitals = {}; for (const k in vit) if (vit[k].value !== '') vitals[k] = Number(vit[k].value);
      const medicines = [...medBody.children].map(tr => { const g = k => tr.querySelector(`[data-k=${k}]`).value.trim(); return { name: g('name'), dosage: g('dosage'), duration: g('duration'), notes: g('notes') }; }).filter(m => m.name);
      return { diagnosis: diag.value.trim(), notes: notes.value, lab_tests: labIn.value, xrays: xrIn.value, other_advice: adv.value, vitals, medicines };
    };
    const saveBtn = el('button', { id: 'rx-save', class: 'btn soft', type: 'button' }, ico('check'), 'Save Clinical Record');
    saveBtn.addEventListener('click', () => busy(saveBtn, async () => {
      try { cur = await api('PATCH', `/patients/${id}/clinical`, collect()); S.dirty = false; fill(status, ico('shieldcheck'), ' Saved to the audited record'); bust('/patients'); bust('/admin/'); toast('Clinical record saved'); }
      catch (e) { toast(e.message, 'bad'); }
    }));
    const printBtn = el('button', { class: 'btn primary', type: 'button', style: { height: '42px' } }, ico('printer'), 'Preview & Print Prescription');
    const doPrint = () => printRx(cur, collect(), atts);
    printBtn.addEventListener('click', doPrint); rxPrint = doPrint;
    const verify = el('button', { class: 'btn ghost sm', type: 'button' }, ico('shield'), 'Verify integrity');
    verify.addEventListener('click', () => busy(verify, async () => { try { const r = await api('GET', `/patients/${id}/integrity`); toast(r.intact ? 'Record integrity verified' : 'WARNING: record changed outside the system', r.intact ? 'ok' : 'bad'); } catch (e) { toast(e.message, 'bad'); } }));

    const switcher = el('select', { style: { width: 'auto', 'min-width': '210px' }, 'aria-label': 'Switch patient' }, (list.length ? list : [p]).map(x => el('option', { value: x.masked_id, text: `${pname(x)} (${x.masked_id})` })));
    switcher.value = id;
    switcher.addEventListener('change', async () => {
      if (S.dirty && !(await confirmBox('Discard unsaved changes?', 'This prescription has changes that are not saved yet.', 'Discard', 'danger'))) { switcher.value = id; return; }
      show(switcher.value);
    });
    fill(body,
      el('div', { class: 'panel', style: { padding: '18px 22px' } }, el('div', { class: 'row', style: { 'justify-content': 'space-between' } },
        el('div', { class: 'row nowrap', style: { gap: '14px' } }, el('div', { class: 'tile', style: { width: '52px', height: '52px' } }, ico('users')),
          el('div', {}, el('div', { class: 'row nowrap' }, el('h3', { style: { 'font-size': '20px' }, text: pname(p) }), el('span', { class: 'id-chip', text: id }), bandChip(p.triage_band)),
            el('div', { class: 'muted sm', text: `${p.gender}, ${p.age} Years Old${p.phone ? ' | Contact: ' + pphone(p.phone) : ''}` }))),
        el('div', { class: 'row nowrap' }, el('span', { class: 'muted sm', text: 'Switch Patient:' }), switcher))),
      el('div', { class: 'panel' },
        el('div', { class: 'panel-h' }, el('div', { class: 'tile' }, ico('fileSig')), el('div', {}, el('h3', { text: 'OPD Consultation & Clinical Notes' }), el('p', { text: 'Fill diagnosis, short medical notes, medications, and attach lab / X-ray reports.' })), el('span', { class: 'spacer' }),
          el('button', { class: 'btn soft sm', type: 'button', onclick: pick }, ico('paperclip'), 'Attach File')),
        el('div', { class: 'inset', style: { 'margin-bottom': '16px' } }, el('div', { class: 'xs muted', style: { 'margin-bottom': '4px' }, text: 'Reported symptoms (from registration)' }), el('div', { text: p.symptoms || '—' }), el('div', { class: 'xs muted', style: { 'margin-top': '8px' }, text: `Triage: ${bandLong(p.triage_band)}. ${p.triage_rationale}` })),
        el('div', { class: 'g2' }, field('Primary Clinical Diagnosis', diag), field('Short Medical Summary / Observation Note', notes)),
        el('div', { class: 'g4' }, Object.entries(vit).map(([k, i]) => field({ spo2: 'SpO₂ %', pulse: 'Pulse (bpm)', sbp: 'Systolic BP', temp_f: 'Temp °F' }[k], i))),
        el('div', { class: 'g2' }, field('Lab orders', labIn), field('X-ray orders', xrIn)),
        el('div', { class: 'row', style: { 'justify-content': 'space-between', margin: '6px 0 10px' } }, el('span', { class: 'sec-t', text: 'Medication Rx Box' }),
          el('button', { class: 'btn soft sm', type: 'button', onclick: () => { medBody.append(medRow()); syncHint(); mark(); const last = medBody.lastElementChild.querySelector('input'); if (last) last.focus(); } }, ico('plus'), 'Add Medicine')),
        el('div', { class: 'tbl-wrap rx', style: { 'margin-bottom': '16px' } }, el('table', { class: 'tbl rx' }, el('thead', {}, el('tr', {}, ['Medicine Name & Dose', 'Frequency / Dosage', 'Duration', 'Special Instructions', 'Action'].map(h => el('th', { text: h })))), medBody), hint),
        filesBox, el('div', { style: { 'margin-top': '16px' } }, field('Other advice', adv)),
        el('div', { class: 'foot-line', style: { 'align-items': 'center' } }, el('div', { class: 'row nowrap' }, status, verify), el('div', { class: 'row nowrap' }, saveBtn, printBtn))),
      secOverride(p, id, () => { if (!S.dirty) show(id); else toast('Triage updated. Save your edits to see it here.'); }));
  }
  get('/patients?limit=200', 10000).then(v => {
    if (stale()) return;
    list = v;
    if (!list.length) { fill(body, el('div', { class: 'panel' }, empty('No patients yet', 'Patients registered at the front desk will appear here.'))); return; }
    show(list.some(p => p.masked_id === S.rxPatient) ? S.rxPatient : list[0].masked_id);
  }).catch(e => { if (!stale() && e.status !== 401) failed(body, e); });
}

function printRx(p, f, atts) {
  const cell = (t, st) => el('td', { style: st }, t);
  const rows = f.medicines.length ? f.medicines.map(m => el('tr', {}, el('td', {}, el('b', { text: m.name })), cell(m.dosage), cell(m.duration), cell(m.notes, { color: '#4b5563' })))
    : [el('tr', {}, el('td', { colspan: 4, text: 'No medications prescribed.' }))];
  const sheet = el('div', { id: 'printable', class: 'print-sheet' },
    el('div', { class: 'ph' }, el('div', {}, el('h1', { text: 'PULSEMEX HOSPITAL NETWORK' }), el('div', { style: { color: '#4b5563' }, text: 'Healthcare & Clinical Diagnostic Center' }), el('div', { style: { color: '#6b7280', 'font-size': '12px' }, text: 'SHA-256 Audit Ledger • Offline LAN Server' })),
      el('div', { style: { 'text-align': 'right' } }, el('b', { text: 'OUTPATIENT DEPARTMENT (OPD)' }), el('div', { style: { color: '#6b7280' }, text: `Date: ${new Date().toLocaleDateString()}` }))),
    el('div', { class: 'pbox' }, el('div', {}, el('b', { text: 'Patient Name: ' }), pname(p)), el('div', {}, el('b', { text: 'Patient ID: ' }), p.masked_id),
      el('div', {}, el('b', { text: 'Age / Gender: ' }), `${p.age} Yrs / ${p.gender}`), el('div', {}, el('b', { text: 'Contact: ' }), pphone(p.phone) || '—')),
    el('h4', { text: 'Clinical Diagnosis & Summary' }), el('div', { style: { 'font-weight': '700', 'font-size': '15px' }, text: f.diagnosis || 'Not recorded' }),
    f.notes && el('div', { style: { background: '#f9fafb', border: '1px solid #e5e7eb', 'border-radius': '6px', padding: '8px 10px', margin: '8px 0', 'white-space': 'pre-wrap' }, text: f.notes }),
    el('h4', { text: 'Rx - Prescribed Medications' }), el('table', {}, el('thead', {}, el('tr', {}, ['Medication', 'Dosage', 'Duration', 'Instructions'].map(h => el('th', { text: h })))), el('tbody', {}, rows)),
    f.other_advice && el('div', {}, el('h4', { text: 'Advice' }), el('div', { style: { 'white-space': 'pre-wrap' }, text: f.other_advice })),
    atts.length > 0 && el('div', {}, el('h4', { text: 'Attached Reports & Scans' }), el('ul', { style: { margin: '4px 0', 'padding-left': '18px' } }, atts.map(a => el('li', { text: `${a.filename} (${fdt(a.created_at)})` })))),
    el('div', { class: 'sign' }, el('div', { text: S.me.display || S.me.username }), el('div', { text: 'Signature / Stamp' })));
  modal({ title: 'Printable Document Preview', wide: true, body: sheet, actions: [{ label: 'Close' }, { label: 'Execute Print', kind: 'primary', keepOpen: true, onClick: () => { window.print(); return false; } }] });
}

/* ======================= DEPARTMENT MODULES (terminal workstations) ======================= */
function termHead(icon, title, sub, tone = 'sky') { return el('div', { class: 'term-h' }, el('div', { class: 'tile ' + tone }, ico(icon)), el('div', {}, el('h3', { text: title }), el('p', { text: sub }))); }
const termTitle = () => `${roleLabel(S.me.role)} Terminal Workstation`;
function patientSelect(list, value, onchange) {
  const s = el('select', { style: { width: 'auto', 'min-width': '260px' }, 'aria-label': 'Patient' }, list.map(p => el('option', { value: p.masked_id, text: `${pname(p)} (${p.masked_id})` })));
  if (value) s.value = value;
  s.addEventListener('change', () => onchange(s.value));
  return s;
}
function viewDepartment(root, stale) {
  ({ frontdesk: termFront, doctor: termDoctor, radiology: termScan, lab: termScan, pharmacy: termPharmacy, hod_admin: termAdmin })[S.me.role](root, stale);
}
function termFront(root, stale) {
  const box = el('div');
  fill(root, el('div', { class: 'panel' }, termHead('userplus', termTitle(), 'Register new arrivals, triage them instantly and send them to the doctor queue.', 'em'),
    el('div', { class: 'inset', style: { 'text-align': 'center' } }, el('div', { style: { 'font-weight': '700', 'margin-bottom': '4px' }, text: 'New Patient Intake' }),
      el('p', { class: 'muted sm', style: { margin: '0 0 14px' }, text: 'A rule-based triage suggestion appears as you type. A clinician confirms the final band.' }),
      el('button', { class: 'btn primary', type: 'button', onclick: () => openRegister(() => { bust('/patients'); load(); }) }, ico('plus'), 'Register New Patient ', el('span', { class: 'kbd', text: 'N' }))),
    el('div', { style: { 'margin-top': '22px' } }, el('div', { class: 'sec-t', style: { 'margin-bottom': '8px' }, text: 'Recent registrations' }), box)));
  const draw = list => { const rec = [...list].sort((a, b) => (b.created_at || '').localeCompare(a.created_at || '')).slice(0, 6);
    fill(box, rec.length ? el('div', { class: 'list' }, rec.map(p => el('div', { class: 'li' }, bandChip(p.triage_band), el('b', { text: pname(p) }), el('span', { class: 'muted mono sm', text: p.masked_id }), el('span', { class: 'spacer' }), el('span', { class: 'muted sm', text: ago(p.created_at) })))) : empty('No registrations yet', '')); };
  const hit = peek('/patients?limit=200'); if (hit) draw(hit);
  function load() { get('/patients?limit=200', 0).then(v => { if (!stale()) draw(v); }).catch(() => {}); }
  load();
}
function termDoctor(root, stale) {
  const stockBox = el('div');
  fill(root, el('div', { class: 'panel' }, termHead('steth', termTitle(), 'Formulary and stock lookup while prescribing. Open the prescription editor to write orders.', 'sky'),
    el('div', { class: 'row', style: { 'margin-bottom': '16px' } }, el('button', { class: 'btn primary', type: 'button', onclick: () => go('prescription') }, ico('fileSig'), 'Open Prescription Editor')),
    el('div', { class: 'sec-t', style: { 'margin-bottom': '10px' }, text: 'Pharmacy stock (read-only)' }), stockBox));
  viewPharmacy(stockBox, stale, true);
}
function termScan(root, stale) {
  const isRad = S.me.role === 'radiology', slot = el('div'), pick = el('div');
  fill(root, el('div', { class: 'panel' }, termHead(isRad ? 'scan' : 'flask', termTitle(), 'Departmental action portal for processing diagnostic results and uploads.', isRad ? 'sky' : 'amber'),
    el('div', { class: 'inset', style: { 'text-align': 'center', 'margin-bottom': '16px' } }, el('div', { style: { 'font-weight': '700' }, text: isRad ? 'Upload New Diagnostic Scan / Report' : 'Upload New Lab Result / Report' }),
      el('p', { class: 'muted sm', style: { margin: '4px 0 12px' }, text: `Choose the patient, attach the ${isRad ? 'X-ray image or PDF report' : 'lab report'} and add findings.` }), pick), slot));
  async function loadFor(id) {
    fill(slot, skeleton(2));
    try {
      const [reports, atts] = await Promise.all([api('GET', `/patients/${id}/reports`), api('GET', `/patients/${id}/attachments`)]);
      if (stale()) return;
      const refresh = () => { bust('/patients'); loadFor(id); };
      fill(slot, secAttachments(atts, id, refresh), secReports(reports, id, refresh));
    } catch (e) { if (!stale() && e.status !== 401) fill(slot, empty('Could not load this patient', e.message)); }
  }
  get('/patients?limit=200', 10000).then(list => {
    if (stale()) return;
    if (!list.length) { fill(pick, el('div', { class: 'muted', text: 'No patients registered yet.' })); fill(slot); return; }
    const first = list.some(p => p.masked_id === S.rxPatient) ? S.rxPatient : list[0].masked_id;
    fill(pick, el('div', { class: 'row', style: { 'justify-content': 'center' } }, el('span', { class: 'muted sm', text: 'Patient ID:' }), patientSelect(list, first, loadFor)));
    loadFor(first);
  }).catch(e => { if (!stale() && e.status !== 401) failed(root, e); });
}
function termPharmacy(root, stale) {
  const orderBox = el('div'), stockBox = el('div'), selHolder = el('div', { class: 'row', style: { 'margin-bottom': '14px' } });
  fill(root, el('div', { class: 'panel' }, termHead('pill', termTitle(), 'Dispense prescriptions against live stock. Every dispense is written to the audit ledger.', 'rose'),
      el('div', { class: 'inset' }, el('div', { style: { color: 'var(--em4)', 'font-weight': '700', 'margin-bottom': '10px' }, text: 'Prescription Dispense Queue' }), selHolder, orderBox)),
    el('div', { class: 'panel' }, el('div', { class: 'panel-h' }, el('div', {}, el('h3', { text: 'Medicine Stock' }), el('p', { text: 'Live inventory with low-stock and expiry flags' }))), stockBox));
  const drawStock = () => viewPharmacy(stockBox, stale, true);
  drawStock();
  async function loadOrder(id) {
    fill(orderBox, skeleton(2));
    try {
      const [p, stock] = await Promise.all([api('GET', `/patients/${id}`), get('/pharmacy/stock', 5000)]);
      if (stale()) return;
      fill(orderBox, el('div', { class: 'muted sm', style: { 'margin-bottom': '10px' } }, 'Current order for ', el('b', { text: pname(p) }), ':'),
        secMeds(p, id, stock, () => { bust('/patients'); bust('/pharmacy'); loadQueue(); drawStock(); }));
    } catch (e) { if (!stale() && e.status !== 401) fill(orderBox, empty('Could not load this order', e.message)); }
  }
  async function loadQueue() {
    try {
      const all = await get('/patients?limit=200', 0); if (stale()) return;
      const queue = all.filter(p => (p.medicines || []).length && p.status !== 'Dispensed');
      if (!queue.length) { fill(selHolder); fill(orderBox, empty('Nothing to dispense', 'New prescriptions from doctors appear here.')); return; }
      fill(selHolder, el('span', { class: 'muted sm', text: 'Patient:' }), patientSelect(queue, queue[0].masked_id, loadOrder));
      loadOrder(queue[0].masked_id);
    } catch (e) { if (!stale() && e.status !== 401) fill(orderBox, empty('Could not load the queue', e.message)); }
  }
  loadQueue();
}
function termAdmin(root, stale) {
  swr('/admin/overview', root, stale, o => fill(root, el('p', { class: 'muted', style: { 'margin-top': 0 }, text: 'Open any department as the administrator. You see exactly what its staff see, and every action is logged under your name.' }), deptGrid(o.departments)));
}

/* ======================= EXCEL EXPORTS ======================= */
async function copyText(text, btn) {
  try { await navigator.clipboard.writeText(text); }
  catch { const t = el('textarea', { value: text, style: { position: 'fixed', opacity: '0' } }); document.body.append(t); t.select(); try { document.execCommand('copy'); } catch { /* manual copy */ } t.remove(); }
  if (btn) { const o = btn.textContent; btn.textContent = 'Copied'; setTimeout(() => { btn.textContent = o; }, 1400); }
}
function liveLinkHelp(k) {
  const file = k.scope === 'all' ? 'workbook.xlsx' : `${k.scope}.csv`, url = `${location.origin}/api/live/${file}`;
  const m = k.scope === 'all'
    ? `let\n    Source = Excel.Workbook(Web.Contents("${url}", [Headers = [#"X-Export-Key" = "${k.key}"]]), null, true)\nin\n    Source`
    : `let\n    Source = Csv.Document(\n        Web.Contents("${url}", [Headers = [#"X-Export-Key" = "${k.key}"]]),\n        [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),\n    Data = Table.PromoteHeaders(Source, [PromoteAllScalars = true])\nin\n    Data`;
  const row = (label, value) => { const b = el('button', { class: 'btn sm', type: 'button', text: 'Copy' }); b.addEventListener('click', () => copyText(value, b));
    return el('div', { style: { 'margin-bottom': '10px' } }, el('div', { class: 'xs muted', style: { 'margin-bottom': '4px' }, text: label }), el('div', { class: 'row nowrap' }, el('input', { value, readOnly: true, 'aria-label': label, class: 'mono' }), b)); };
  const step = (n, ...kids) => el('div', { class: 'row nowrap', style: { 'align-items': 'flex-start', 'margin-bottom': '8px' } }, el('span', { class: 'id-chip', text: n }), el('div', { class: 'sm' }, kids));
  const code = el('textarea', { value: m, readOnly: true, class: 'mono', style: { 'min-height': '150px', 'font-size': '12px' }, 'aria-label': 'Power Query code' });
  const cb = el('button', { class: 'btn sm', type: 'button', text: 'Copy code' }); cb.addEventListener('click', () => copyText(m, cb));
  return el('div', {},
    el('div', { class: 'inset', style: { 'border-color': 'rgba(245,158,11,.5)', 'margin-bottom': '14px' } }, el('b', { text: 'Copy this now: ' }), 'the key is shown only once. Anyone holding it can read this data until it expires or you revoke it, so keep it private.'),
    el('div', { class: 'sec-t', style: { 'margin-bottom': '8px' }, text: 'Option A: easiest (no code)' }),
    step('1', 'In Excel: ', el('b', { text: 'Data → Get Data → From Other Sources → From Web' }), ', then click ', el('b', { text: 'Advanced' }), '.'),
    step('2', 'Paste the address into ', el('b', { text: 'URL parts' }), ', and add one ', el('b', { text: 'HTTP request header parameter' }), ' with the name and value below.'),
    row('Address (URL)', url), row('Header name', 'X-Export-Key'), row('Header value (the key)', k.key),
    step('3', 'Click OK. If Excel asks how to connect choose ', el('b', { text: 'Anonymous' }), ' (the key is already sent). Then ', el('b', { text: 'Load' }), '.'),
    el('div', { class: 'sec-t', style: { margin: '16px 0 8px' }, text: 'Option B: Power Query code' }), code, el('div', { style: { 'margin-top': '8px' } }, cb),
    el('div', { class: 'sec-t', style: { margin: '16px 0 8px' }, text: 'Make it refresh by itself' }),
    step('•', 'Data → Queries & Connections → right-click your query → ', el('b', { text: 'Properties' }), '. Tick ', el('b', { text: 'Refresh every 1 minutes' }), ' and ', el('b', { text: 'Refresh data when opening the file' }), '.'),
    el('div', { class: 'hint', style: { 'margin-top': '6px' }, text: 'Excel pulls fresh data from PulseMex on that timer. The Excel file must be open on a PC that can reach this server.' }));
}

function viewExports(root, stale) {
  const isAdmin = can('hod_admin');
  const cat = el('div'), keysBox = el('div');
  let catalog = [];
  const dl = (file, btn) => busy(btn, () => download('/exports/' + file, file).catch(x => toast(x.message, 'bad')));
  const dsCard = (d, i) => {
    const x = el('button', { class: 'btn soft sm', type: 'button', dataset: { file: d.name + '.xlsx' } }, ico('sheet'), 'Excel');
    const c = el('button', { class: 'btn ghost sm', type: 'button', dataset: { file: d.name + '.csv' } }, 'CSV');
    [x, c].forEach(b => b.addEventListener('click', () => dl(b.dataset.file, b)));
    return el('div', { class: 'card dept', dataset: { dataset: d.name }, style: { animation: 'rise .35s var(--ease) both', 'animation-delay': Math.min(i, 8) * 40 + 'ms' } },
      el('div', { class: 'row nowrap' }, el('div', { class: 'tile' }, ico('sheet')), el('div', {}, el('b', { text: d.title }), el('div', { class: 'muted sm', text: d.description }))),
      el('div', { class: 'row' }, x, c));
  };
  const all = el('button', { class: 'btn primary', type: 'button', id: 'dl-all' }, ico('dl'), 'Download everything (.xlsx)');
  all.addEventListener('click', () => dl('workbook.xlsx', all));
  const scope = el('select', { 'aria-label': 'Dataset for the live link' }), label = el('input', { placeholder: 'Label, e.g. Office laptop', 'aria-label': 'Label', maxlength: 60 });
  const days = el('select', { 'aria-label': 'Valid for' }, [['30', '30 days'], ['90', '90 days'], ['365', '1 year']].map(([v, t]) => el('option', { value: v, text: t }))); days.value = '90';
  const create = el('button', { class: 'btn primary', type: 'button', id: 'live-create' }, ico('plus'), 'Create live link');
  create.addEventListener('click', () => busy(create, async () => {
    try {
      const k = await api('POST', '/export-keys', { scope: scope.value, label: label.value, days: Number(days.value) });
      label.value = ''; bust('/export-keys'); loadKeys();
      modal({ title: 'Your live link is ready', wide: true, body: liveLinkHelp(k), actions: [{ label: 'Done', kind: 'primary' }] });
    } catch (e) { toast(e.message, 'bad'); }
  }));
  const name = k => (catalog.find(d => d.name === k) || {}).title || (k === 'all' ? 'Everything (all sheets)' : k);
  function drawKeys(keys) {
    const head = ['Label', 'Dataset', ...(isAdmin ? ['Owner'] : []), 'Key', 'Expires', 'Last used', 'Status', ''];
    fill(keysBox, keys.length ? el('div', { class: 'tbl-wrap' }, el('table', { class: 'tbl' }, el('thead', {}, el('tr', {}, head.map(h => el('th', { text: h })))),
      el('tbody', { class: 'noanim' }, keys.map(k => el('tr', { dataset: { key: k.id } },
        el('td', {}, el('b', { text: k.label })), el('td', { text: name(k.scope) }), isAdmin && el('td', { class: 'mono sm', text: k.username }), el('td', { class: 'mono sm', text: k.hint }),
        el('td', { class: 'sm', text: (k.expires_at || '').slice(0, 10) }), el('td', { class: 'sm muted', text: k.last_used ? ago(k.last_used) : 'never' }),
        el('td', {}, chip(k.status, k.status === 'active' ? 'ok' : 'bad')),
        el('td', { class: 'act' }, k.status === 'active' && el('button', { class: 'btn danger sm', type: 'button', dataset: { revoke: k.id } }, 'Revoke'))))))) : el('div', { class: 'muted sm', text: 'No live links yet.' }));
  }
  keysBox.addEventListener('click', async e => {
    const b = e.target.closest('[data-revoke]'); if (!b) return;
    if (!(await confirmBox('Revoke this live link?', 'Excel files using it will stop refreshing immediately.', 'Revoke', 'danger'))) return;
    try { await api('DELETE', '/export-keys/' + b.dataset.revoke); bust('/export-keys'); toast('Live link revoked'); loadKeys(); } catch (x) { toast(x.message, 'bad'); }
  });
  function loadKeys() { return get('/export-keys', 0).then(v => { if (!stale()) drawKeys(v); }).catch(() => {}); }
  fill(root,
    el('div', { class: 'panel' }, el('div', { class: 'panel-h' }, el('div', { class: 'tile' }, ico('sheet')), el('div', {}, el('h3', { text: 'Export to Excel' }),
      el('p', { text: 'Each download is a snapshot of right now. You only get what your department may see; patient names stay masked exactly as on your screens.' })), el('span', { class: 'spacer' }), all), cat),
    el('div', { class: 'panel' }, el('div', { class: 'panel-h' }, el('div', { class: 'tile em' }, ico('refresh')), el('div', {}, el('h3', { text: 'Keep Excel updated automatically' }),
      el('p', { text: 'Create a live link once, paste it into Excel, and Excel refreshes itself from PulseMex on a timer. Links are read-only, expire, and can be revoked.' }))),
      el('div', { class: 'row', style: { 'align-items': 'flex-end', 'margin-bottom': '14px' } }, el('div', { class: 'field', style: { margin: 0, 'min-width': '230px' } }, el('label', { text: 'What should Excel show?' }), scope),
        el('div', { class: 'field', style: { margin: 0, flex: 1, 'min-width': '200px' } }, el('label', { text: 'Label' }), label), el('div', { class: 'field', style: { margin: 0 } }, el('label', { text: 'Valid for' }), days), create), keysBox),
    isAdmin && S.meta && S.meta.auto_export && el('div', { class: 'panel' }, el('div', { class: 'panel-h' }, el('div', { class: 'tile amber' }, ico('building')), el('div', {}, el('h3', { text: 'Files on the server stay up to date' }),
      el('p', { text: 'An Excel folder is configured on this server. Its .xlsx files are rewritten within moments of every change. Patient names there are masked unless your IT admin allowed full names.' })))));
  get('/exports', 60000).then(c => {
    if (stale()) return;
    catalog = c;
    fill(cat, el('div', { class: 'grid c3' }, c.map(dsCard)));
    fill(scope, c.map(d => el('option', { value: d.name, text: d.title })), el('option', { value: 'all', text: 'Everything (all sheets in one workbook)' }));
    get('/export-keys', 0).then(v => { if (!stale()) drawKeys(v); }).catch(() => {});
  }).catch(e => { if (!stale() && e.status !== 401) failed(root, e, () => viewExports(root, stale)); });
}

/* ---------- keyboard shortcuts, start-up ---------- */
const viewStock = (root, stale) => viewPharmacy(root, stale, false);
VIEWS = { dashboard: viewDashboard, patients: viewPatients, prescription: viewPrescription, department: viewDepartment, exports: viewExports, staff: viewStaff, stock: viewStock, ledger: viewLedger, licence: viewLicence };
addEventListener('keydown', e => {
  if (!S.token || e.ctrlKey || e.metaKey || e.altKey || openStack.length) return;
  const t = e.target, typing = t && /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName);
  if (e.key === '/' && !typing) { const s = $('.search input'); if (s) { e.preventDefault(); s.focus(); } }
  if ((e.key === 'n' || e.key === 'N') && !typing && can('frontdesk', 'hod_admin') && ['patients', 'dashboard', 'department'].includes(S.route)) { e.preventDefault(); openRegister(() => { bust('/patients'); navigate(); }); }
});
(async function init() {
  const metaP = fetch('/api/meta').then(r => r.json()).catch(() => ({ roles: {}, multi_tenant: false }));   // starts immediately
  restore(); S.mask = store.get('pm.mask') === '1';
  if (S.token && S.me) { S.meta = await metaP; boot(false); return; }
  showLogin();                                   // paint the portal right away: no waiting on the network
  S.meta = await metaP;
  if (S.meta.multi_tenant && addTenantField) addTenantField();
})();
})();
