// CRM: вращаемая 3D-модель «для нас» — сруб, проёмы, крыша (стропила, обрешётка), пол, потолок.
// Наведите или нажмите на деталь — что это и какой длины; нажмите строку расчёта — детали подсветятся.
import * as THREE from 'three';
import {OrbitControls} from '/static/OrbitControls.js?v=1';

const $ = function (s) { return document.querySelector(s); };
const box = $('#v3d'), msg = $('#v3d-msg'), tip = $('#tip'), dimsBox = $('#dims'), specBox = $('#spec-body');
const params = new URLSearchParams(location.search); params.delete('embed');
let q = params.toString();
const embed = document.body.classList.contains('embed');

const renderer = new THREE.WebGLRenderer({antialias: true, alpha: true});
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.outputColorSpace = THREE.SRGBColorSpace;
box.prepend(renderer.domElement);
const scene = new THREE.Scene();
const cam = new THREE.PerspectiveCamera(34, 1, .1, 300);
const ctl = new OrbitControls(cam, renderer.domElement);
ctl.enableDamping = true; ctl.dampingFactor = .09; ctl.maxPolarAngle = Math.PI * .5 - .02; ctl.minDistance = 1; ctl.maxDistance = 60;
scene.add(new THREE.HemisphereLight(0xfff4e2, 0x8f7c5c, 1.25));
const sun = new THREE.DirectionalLight(0xffffff, 2.1);
sun.position.set(9, 16, 7); sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048);
Object.assign(sun.shadow.camera, {left: -14, right: 14, top: 14, bottom: -14, near: 1, far: 60});
sun.shadow.bias = -0.0004; sun.shadow.normalBias = .03;
scene.add(sun);
const fill = new THREE.DirectionalLight(0xfff2e0, .45); fill.position.set(-10, 6, -8); scene.add(fill);
const ground = new THREE.Mesh(new THREE.CircleGeometry(40, 72), new THREE.ShadowMaterial({opacity: .2}));
ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; scene.add(ground);

const lin = new Float32Array(256);
for (let i = 0; i < 256; i++) { const c = i / 255; lin[i] = c <= .04045 ? c / 12.92 : Math.pow((c + .055) / 1.055, 2.4); }
const HL = [.03, .42, .1], HOVER = [1, .86, .35], DIM = [.62, .6, .56];
let head = null, groups = {}, dims = [], sel = null, hoverEl = null, firstLoad = true;
const hidden = {}; let seeThrough = false, showDims = true;

// ------------------------------------------------------------ загрузка геометрии
let seq = 0, ctrl = null;
function load(query, keepCam) {
  // показываем только последний вариант: прошлый запрос отменяем, опоздавший ответ не рисуем
  q = query; const my = ++seq;
  if (ctrl) ctrl.abort();
  ctrl = new AbortController();
  msg.textContent = head ? 'Обновляем…' : 'Загружаем модель…'; msg.hidden = false; msg.classList.toggle('soft', !!head);
  fetch('/kp/staff3d.bin?' + q, {credentials: 'same-origin', signal: ctrl.signal})
    .then(function (r) { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); })
    .then(function (buf) { if (my === seq) build(buf, keepCam); })
    .catch(function (err) { if (my !== seq || (err && err.name === 'AbortError')) return; msg.textContent = 'Не получилось загрузить модель — обновите страницу'; msg.hidden = false; });
}

function build(buf, keepCam) {
  const hl = new DataView(buf).getUint32(0, true);
  const prev = head;
  head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, hl)));
  const bitsEl = $('#bits'); if (bitsEl && head.bits) bitsEl.textContent = head.bits;
  ownFill();
  Object.values(groups).forEach(function (m) { scene.remove(m); m.geometry.dispose(); m.material.dispose(); });
  groups = {};
  let o = 4 + hl; const pad = function (x) { return (x + 3) & ~3; };
  head.groups.forEach(function (g) {
    const P = new Int16Array(buf, o, g.n * 3); o = pad(o + g.n * 6);
    const N = new Int8Array(buf, o, g.n * 3); o = pad(o + g.n * 3);
    const C = new Uint8Array(buf, o, g.n * 3); o = pad(o + g.n * 3);
    const T = new Uint32Array(buf, o, g.m * 3); o += g.m * 12;
    const pos = new Float32Array(g.n * 3), nrm = new Float32Array(g.n * 3), col = new Float32Array(g.n * 3);
    for (let i = 0; i < g.n * 3; i++) { pos[i] = P[i] / 1000; nrm[i] = N[i] / 127; col[i] = lin[C[i]]; }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geo.setAttribute('normal', new THREE.BufferAttribute(nrm, 3));
    geo.setAttribute('color', new THREE.BufferAttribute(col, 3));
    geo.setIndex(new THREE.BufferAttribute(T, 1));
    const m = new THREE.Mesh(geo, new THREE.MeshLambertMaterial({vertexColors: true, side: THREE.DoubleSide}));
    m.castShadow = true; m.receiveShadow = true;
    m.userData = {name: g.name, el: g.el, n: g.n, orig: col.slice()};
    m.visible = !hidden[g.name];
    scene.add(m); groups[g.name] = m;
  });
  applySee();
  document.querySelectorAll('[data-g]').forEach(function (b) {
    b.hidden = !groups[b.dataset.g]; b.classList.toggle('on', !!groups[b.dataset.g] && !hidden[b.dataset.g]);
  });
  buildDims(); buildSpec();
  sel = null; hoverEl = null;
  msg.hidden = true;
  const same = prev && keepCam && prev.A === head.A && prev.B === head.B;
  if (!same) view(firstLoad ? 'out' : curView, true);
  firstLoad = false;
}

// ------------------------------------------------------------ виды
let curView = 'out';
const VIEWS = {out: [1, .62, 1.25], top: [.42, 2.1, .78], front: [0, .32, 1], side: [1, .32, 0], back: [-1, .62, -1.25]};
function view(kind, auto) {
  if (!head) return;
  curView = kind;
  const c = new THREE.Vector3(head.extX / 2, head.top * .45, head.extZ / 2);
  const span = Math.max(head.A + head.extX, head.B + head.extZ, head.roof_top);
  const dir = new THREE.Vector3().fromArray(VIEWS[kind] || VIEWS.out).normalize();
  if (!auto && groups.roof) setGroup('roof', kind !== 'top');
  const fitW = cam.aspect < 1.35 ? 1.35 / Math.max(cam.aspect, .4) : 1;   // узкое окно — отодвигаемся, чтобы сруб влез по ширине
  cam.position.copy(c).addScaledVector(dir, span * 2.05 * fitW); ctl.target.copy(c); ctl.update();
  document.querySelectorAll('[data-view]').forEach(function (b) { b.classList.toggle('on', b.dataset.view === kind); });
}
function setGroup(g, on) {
  hidden[g] = !on;
  if (groups[g]) groups[g].visible = on;
  const b = document.querySelector('[data-g="' + g + '"]'); if (b) b.classList.toggle('on', on);
}
function applySee() {
  const m = groups.srub; if (!m) return;
  m.material.transparent = seeThrough; m.material.opacity = seeThrough ? .2 : 1; m.material.depthWrite = !seeThrough;
  m.castShadow = !seeThrough; m.material.needsUpdate = true;
}

// ------------------------------------------------------------ подсветка деталей
function paint() {
  Object.values(groups).forEach(function (m) {
    const col = m.geometry.attributes.color, a = col.array, orig = m.userData.orig, el = m.userData.el;
    a.set(orig);
    el.forEach(function (e, i) {
      const tag = head.tags[e[2]];
      const on = sel && sel.has(tag), hov = hoverEl && hoverEl.m === m && hoverEl.i === i;
      if (!on && !hov && !sel) return;
      // выбранные — ярко-зелёные, остальные при выборе — приглушённые, под курсором — светлые
      const c = hov ? HOVER : on ? HL : DIM, k = hov ? .6 : on ? .85 : .6;
      const v0 = e[1], v1 = i + 1 < el.length ? el[i + 1][1] : m.userData.n;
      for (let v = v0 * 3; v < v1 * 3; v += 3) {
        a[v] = a[v] * (1 - k) + c[0] * k; a[v + 1] = a[v + 1] * (1 - k) + c[1] * k; a[v + 2] = a[v + 2] * (1 - k) + c[2] * k;
      }
    });
    col.needsUpdate = true;
  });
}

// ------------------------------------------------------------ наведение / нажатие: что за деталь
const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
function pick(x, y) {
  const r = renderer.domElement.getBoundingClientRect();
  ndc.set((x - r.left) / r.width * 2 - 1, -(y - r.top) / r.height * 2 + 1);
  ray.setFromCamera(ndc, cam);
  const list = Object.values(groups).filter(function (m) { return m.visible && !(seeThrough && m.userData.name === 'srub'); });
  const hit = ray.intersectObjects(list, false)[0];
  if (!hit) return null;
  const m = hit.object, el = m.userData.el, f = hit.faceIndex;
  let lo = 0, hi = el.length - 1;
  while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (el[mid][0] <= f) lo = mid; else hi = mid - 1; }
  return {m: m, i: lo, label: head.labels[el[lo][3]]};
}
function showTip(p, x, y) {
  const r = box.getBoundingClientRect();
  if (!p) { tip.hidden = true; return; }
  tip.textContent = p.label; tip.hidden = false;
  const tx = Math.min(x - r.left + 14, r.width - tip.offsetWidth - 6), ty = Math.max(y - r.top - 34, 4);
  tip.style.transform = 'translate(' + tx + 'px,' + ty + 'px)';
}
let mvPending = null, down = null;
renderer.domElement.addEventListener('pointermove', function (e) {
  if (e.pointerType !== 'mouse' || e.buttons) { tip.hidden = true; return; }
  mvPending = [e.clientX, e.clientY];
});
renderer.domElement.addEventListener('pointerleave', function () { mvPending = null; hoverEl = null; tip.hidden = true; paint(); });
renderer.domElement.addEventListener('pointerdown', function (e) { down = [e.clientX, e.clientY]; });
renderer.domElement.addEventListener('pointerup', function (e) {
  if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) return;
  const p = pick(e.clientX, e.clientY);
  hoverEl = p; paint(); showTip(p, e.clientX, e.clientY);
  if (e.pointerType !== 'mouse') { clearTimeout(showTip._t); showTip._t = setTimeout(function () { tip.hidden = true; hoverEl = null; paint(); }, 3500); }
});
function hoverTick() {
  if (!mvPending) return;
  const [x, y] = mvPending; mvPending = null;
  const p = pick(x, y);
  const changed = (p && (!hoverEl || hoverEl.m !== p.m || hoverEl.i !== p.i)) || (!p && hoverEl);
  hoverEl = p; showTip(p, x, y);
  if (changed) paint();
}

// ------------------------------------------------------------ подписи размеров
function buildDims() {
  dimsBox.innerHTML = '';
  dims = head.dims.map(function (d) {
    const el = document.createElement('div'); el.className = 'dim' + (d.op ? ' op' : ''); el.textContent = d.t; dimsBox.appendChild(el);
    return {el: el, p: new THREE.Vector3().fromArray(d.p), g: d.g || ''};
  });
}
const tmp = new THREE.Vector3();
function dimsTick() {
  const w = box.clientWidth, h = box.clientHeight;
  dims.forEach(function (d) {
    const vis = showDims && (!d.g || (groups[d.g] && groups[d.g].visible));
    tmp.copy(d.p).project(cam);
    if (!vis || tmp.z > 1) { d.el.style.display = 'none'; return; }
    d.el.style.display = '';
    d.el.style.transform = 'translate(' + ((tmp.x + 1) / 2 * w - d.el.offsetWidth / 2) + 'px,' + ((1 - tmp.y) / 2 * h - 11) + 'px)';
  });
}

// ------------------------------------------------------------ панель «Что считаем»
function buildSpec() {
  if (!specBox) return;
  const esc = function (s) { return String(s).replace(/[&<>"]/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]; }); };
  specBox.innerHTML = head.spec.sections.map(function (s) {
    return '<section><h3>' + esc(s.h) + '</h3>' + s.rows.map(function (r) {
      return '<div class="row' + (r.hl ? ' hl' : '') + (r.b ? ' b' : '') + '"' + (r.hl ? ' data-hl="' + r.hl.join(',') + '" title="Подсветить на модели"' : '') + '>' +
        '<span>' + esc(r.t) + '</span><b>' + esc(r.v || '—') + '</b></div>';
    }).join('') + '</section>';
  }).join('') + '<p class="note">' + esc(head.spec.note) + '</p>';
}
document.addEventListener('click', function (e) {
  const row = e.target.closest('.row[data-hl]');
  if (!row) return;
  const was = row.classList.contains('sel');
  document.querySelectorAll('.row.sel').forEach(function (x) { x.classList.remove('sel'); });
  if (was) { sel = null; } else {
    row.classList.add('sel'); sel = new Set(row.dataset.hl.split(','));
    // показать нужную группу, если спрятана
    const need = {rafter: 'roof', batten: 'roof', plate: 'roof', post: 'roof', brace: 'roof', 'beam-floor': 'floor', 'board-floor': 'floor', 'beam-vfloor': 'floor', 'board-vfloor': 'floor', 'beam-ceiling': 'ceiling', 'board-ceiling': 'ceiling'};
    sel.forEach(function (t) { if (need[t] && hidden[need[t]]) setGroup(need[t], true); });
    if (['beam-floor', 'board-floor', 'beam-vfloor', 'board-vfloor', 'beam-ceiling', 'board-ceiling'].some(function (t) { return sel.has(t); }) && curView !== 'top') view('top', true);
    if (['beam-floor', 'board-floor', 'beam-vfloor', 'board-vfloor'].some(function (t) { return sel.has(t); })) { if (groups.ceiling && groups.ceiling.visible) setGroup('ceiling', false); if (groups.roof && groups.roof.visible) setGroup('roof', false); }
    if (sel.has('beam-ceiling') || sel.has('board-ceiling')) { if (groups.roof && groups.roof.visible) setGroup('roof', false); }
  }
  paint();
});

// ------------------------------------------------------------ кнопки
document.addEventListener('click', function (e) {
  const g = e.target.closest('[data-g]'); if (g) { setGroup(g.dataset.g, !!hidden[g.dataset.g]); return; }
  const v = e.target.closest('[data-view]'); if (v) { view(v.dataset.view); return; }
  const t = e.target.closest('[data-t]'); if (!t) return;
  if (t.dataset.t === 'see') { seeThrough = !seeThrough; t.classList.toggle('on', seeThrough); applySee(); }
  if (t.dataset.t === 'dims') { showDims = !showDims; t.classList.toggle('on', showDims); }
  if (t.dataset.t === 'spec') { document.body.classList.toggle('spec-open'); t.classList.toggle('on', document.body.classList.contains('spec-open')); setTimeout(size, 30); }
  if (t.dataset.t === 'full') { window.open('/kp/3d?' + q, '_blank', 'noopener'); }
});

// ------------------------------------------------------------ свои значения (только модель и количество)
const OWN = {rs: [.2, 1.5, 2], rn: [2, 80, 0], rsec: 's', bs: [.05, 1, 2], bn: [2, 120, 0], bsec: 's',
             js: [.2, 1.5, 2], jn: [2, 80, 0], jsec: 's', ft: [15, 80, 0], ct: [10, 60, 0],
             ps: [.3, 3, 2], psec: 's', tsec: 's', dsec: 's'};
function ownVal(k, raw) {
  raw = String(raw || '').trim().toLowerCase();
  if (!raw) return '';
  if (OWN[k] === 's') {
    const m = raw.match(/^(\d{2,3})\s*[xх×*]\s*(\d{2,3})$/);
    return m && +m[1] >= 10 && +m[1] <= 400 && +m[2] >= 10 && +m[2] <= 400 ? (+m[1]) + 'x' + (+m[2]) : null;
  }
  const x = parseFloat(raw.replace(',', '.')), L = OWN[k];
  if (!isFinite(x) || x < L[0] || x > L[1]) return null;
  return String(L[2] ? Math.round(x * 100) / 100 : Math.round(x));
}
function ownFill() {
  const p = new URLSearchParams(q);
  document.querySelectorAll('[data-o]').forEach(function (el) {
    if (document.activeElement === el) return;
    const v = p.get(el.dataset.o) || '';
    el.value = OWN[el.dataset.o] === 's' ? v : v.replace('.', ',');
    el.classList.toggle('set', !!v); el.classList.remove('bad');
  });
  const d = $('#own'); if (d && [...p.keys()].some(function (k) { return k in OWN; })) d.open = true;
  const fr = $('#own-frame'); if (fr) fr.hidden = p.get('rt') !== 's';   // каркас — только у односкатной
}
let ownT = null;
function ownApply() {
  const p = new URLSearchParams(q), own = new URLSearchParams();
  Object.keys(OWN).forEach(function (k) { p.delete(k); });
  let bad = false;
  Object.keys(OWN).forEach(function (k) {
    const el = document.querySelector('[data-o="' + k + '"]'); if (!el) return;
    const v = ownVal(k, el.value);
    el.classList.toggle('bad', v === null); el.classList.toggle('set', !!v);
    if (v === null) bad = true; else if (v) { p.append(k, v); own.append(k, v); }
  });
  if (bad) return;
  const nq = p.toString();
  if (nq !== q) load(nq, true);
  // сохранить в КП (поле формы) — форма КП пересчитает и пришлёт ту же ссылку
  const msgO = {type: 'staff3d-own', own: own.toString()};
  if (embed && window.parent !== window) window.parent.postMessage(msgO, location.origin);
  else if (window.opener) try { window.opener.postMessage(msgO, location.origin); } catch (err) { /* окно КП закрыто */ }
}
document.addEventListener('input', function (e) {
  if (!e.target.dataset || !e.target.dataset.o) return;
  clearTimeout(ownT); ownT = setTimeout(ownApply, 450);
});
const ownReset = $('#own-reset');
if (ownReset) ownReset.addEventListener('click', function () {
  document.querySelectorAll('[data-o]').forEach(function (el) { el.value = ''; }); ownApply();
});

// из формы КП: новые параметры без перезагрузки страницы (камера остаётся, если размеры те же)
window.addEventListener('message', function (e) {
  if (e.origin !== location.origin || !e.data || e.data.type !== 'staff3d-q' || e.data.q === q) return;
  // свои значения задаются здесь: если форма прислала то же самое, но со старыми своими — не откатываем
  const strip = function (s) { const p = new URLSearchParams(s); Object.keys(OWN).forEach(function (k) { p.delete(k); }); return p.toString(); };
  if (strip(e.data.q) === strip(q)) return;
  const mine = new URLSearchParams(q), p = new URLSearchParams(e.data.q);
  Object.keys(OWN).forEach(function (k) { p.delete(k); });
  Object.keys(OWN).forEach(function (k) { if (mine.get(k)) p.append(k, mine.get(k)); });
  load(p.toString(), true);
});

function size() {
  const w = box.clientWidth, h = box.clientHeight;
  renderer.setSize(w, h, false); cam.aspect = w / Math.max(h, 1); cam.updateProjectionMatrix();
}
new ResizeObserver(size).observe(box); size();
renderer.setAnimationLoop(function () { ctl.update(); hoverTick(); renderer.render(scene, cam); dimsTick(); });
if (embed && window.innerWidth >= 860) {    // встроенная во всю ширину — расчёт сразу открыт
  document.body.classList.add('spec-open');
  const sb = document.querySelector('[data-t="spec"]'); if (sb) sb.classList.add('on');
}
size();
load(q, false);
if (embed && window.parent !== window) window.parent.postMessage({type: 'staff3d-ready', q: q}, location.origin);
else if (window.opener) try { window.opener.postMessage({type: 'staff3d-ready', q: q}, location.origin); } catch (err) { /* нет окна КП */ }
