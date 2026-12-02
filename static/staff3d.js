// CRM: вращаемая 3D-модель «для нас» — сруб, проёмы, крыша (стропила, обрешётка), пол, потолок. Только для сотрудников.
import * as THREE from 'three';
import {OrbitControls} from '/static/OrbitControls.js?v=1';

const box = document.getElementById('v3d'), msg = document.getElementById('v3d-msg');
const q = location.search.slice(1);
const renderer = new THREE.WebGLRenderer({antialias: true, alpha: true});
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.outputColorSpace = THREE.SRGBColorSpace;
box.appendChild(renderer.domElement);
const scene = new THREE.Scene();
const cam = new THREE.PerspectiveCamera(34, 1, .1, 300);
const ctl = new OrbitControls(cam, renderer.domElement);
ctl.enableDamping = true; ctl.dampingFactor = .09; ctl.maxPolarAngle = Math.PI * .5 - .02; ctl.minDistance = 1.5; ctl.maxDistance = 60;
scene.add(new THREE.HemisphereLight(0xfff4e2, 0x8f7c5c, 1.25));
const sun = new THREE.DirectionalLight(0xffffff, 2.1);
sun.position.set(9, 16, 7); sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048);
Object.assign(sun.shadow.camera, {left: -14, right: 14, top: 14, bottom: -14, near: 1, far: 60});
sun.shadow.bias = -0.0004; sun.shadow.normalBias = .03;
scene.add(sun);
const fill = new THREE.DirectionalLight(0xfff2e0, .45); fill.position.set(-10, 6, -8); scene.add(fill);
const ground = new THREE.Mesh(new THREE.CircleGeometry(40, 72), new THREE.ShadowMaterial({opacity: .2}));
ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; scene.add(ground);

const groups = {}; let head = null;
const lin = new Float32Array(256);
for (let i = 0; i < 256; i++) { const c = i / 255; lin[i] = c <= .04045 ? c / 12.92 : Math.pow((c + .055) / 1.055, 2.4); }

function build(buf) {
  const hl = new DataView(buf).getUint32(0, true);
  head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, hl)));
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
    m.castShadow = true; m.receiveShadow = true; scene.add(m); groups[g.name] = m;
  });
  document.querySelectorAll('[data-g]').forEach(function (b) {
    if (!groups[b.dataset.g]) { b.hidden = true; return; }
    b.classList.add('on');
    b.onclick = function () { const m = groups[b.dataset.g]; m.visible = !m.visible; b.classList.toggle('on', m.visible); };
  });
  msg.hidden = true; view('out');
}

function view(kind) {
  if (!head) return;
  const c = new THREE.Vector3(head.extX / 2, head.top * .45, head.extZ / 2);
  const span = Math.max(head.A + head.extX, head.B + head.extZ, head.roof_top);
  const dir = (kind === 'top' ? new THREE.Vector3(.42, 2.1, .78) : new THREE.Vector3(1, .62, 1.25)).normalize();
  if (kind === 'top' && groups.roof && groups.roof.visible) document.querySelector('[data-g=roof]').click();
  if (kind === 'out' && groups.roof && !groups.roof.visible) document.querySelector('[data-g=roof]').click();
  cam.position.copy(c).addScaledVector(dir, span * 2.05); ctl.target.copy(c); ctl.update();
}
document.querySelectorAll('[data-view]').forEach(function (b) { b.onclick = function () { view(b.dataset.view); }; });

function size() {
  const w = box.clientWidth, h = box.clientHeight;
  renderer.setSize(w, h, false); cam.aspect = w / Math.max(h, 1); cam.updateProjectionMatrix();
}
new ResizeObserver(size).observe(box); size();
renderer.setAnimationLoop(function () { ctl.update(); renderer.render(scene, cam); });

fetch('/kp/staff3d.bin?' + q, {credentials: 'same-origin'})
  .then(function (r) { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); })
  .then(build)
  .catch(function () { msg.textContent = 'Не получилось загрузить модель — обновите страницу'; });
