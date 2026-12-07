// CAD-Cockpit – Viewer. z oben, mm, vorne = -y.
import { T, LOKAL, komma } from './sprache.js';
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { STLLoader } from 'three/addons/loaders/STLLoader.js';
import { toCreasedNormals } from 'three/addons/utils/BufferGeometryUtils.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { computeBoundsTree, acceleratedRaycast } from './vendor/three-mesh-bvh.module.js';
import { marked } from 'marked';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { GTAOPass } from 'three/addons/postprocessing/GTAOPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';

THREE.BufferGeometry.prototype.computeBoundsTree = computeBoundsTree;
THREE.Mesh.prototype.raycast = acceleratedRaycast;
THREE.Object3D.DEFAULT_UP.set(0, 0, 1);

const $ = s => document.querySelector(s);
const url = new URLSearchParams(location.search);
const NURBILD = url.has('nurbild');
if (NURBILD) document.body.classList.add('nurbild');
// Fehler sichtbar machen (auch im Headless-Bild)
function zeigeFehler(t) { const d = document.createElement('pre'); d.style.cssText = 'position:fixed;left:8px;top:8px;margin:0;color:#ff8a80;font:12px Menlo;z-index:9;white-space:pre-wrap'; d.textContent = 'FEHLER ' + t; document.body.appendChild(d); }
addEventListener('error', e => zeigeFehler(`${e.message} @${e.lineno}`));
addEventListener('unhandledrejection', e => zeigeFehler(e.reason?.stack || e.reason));
const fmt = (v, d = 1) => v.toLocaleString(LOKAL, { minimumFractionDigits: d, maximumFractionDigits: d });
const ls = { get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch { return d; } },
             set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} } };

// ---------------------------------------------------------------- Zustand
const S = {
  projekt: null, info: null, ansichten: {},
  A: null, B: null, art: 'neben', modus: 'ton', ortho: false,
  teile: null,             // Set sichtbarer Dateinamen
  werkzeug: 'drehen', marken: [], claude: null, claudeZeigen: false,
  schnitt: { achse: '', t: 0.5, dreh: false },
  massStart: null, strich: null, hover: null,
  filamente: [], bib: [], set: [], oberflaechen: {}, farben: {},   // farben: Dateiname -> {f: filament-id} oder {farbe, ob}
  druck: {},                                     // Pfad der STL -> Ergebnis vom Server (geschnitten)
};

// ---------------------------------------------------------------- Three
const canvas = $('#gl');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.localClippingEnabled = true;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 0.85;
renderer.setScissorTest(true);
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x1e282a);
// Farben aus dem Theme (NeonCipher-Tokens): Bühne, Marken des Menschen (cyan), der Session (violet)
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const F = {};
function themaFarben() {
  Object.assign(F, { ich: css('--cyan') || '#22e6ff', claude: css('--violet') || '#a47bff', mass: css('--ink') || '#eeecfa',
                     text: css('--on-neon') || '#14121f', font: css('--font-mono') || 'monospace' });
  const g = css('--buehne-grund'); if (g) scene.background.set(g);
  neuZeichnen = true;
}
scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture;
scene.environmentIntensity = 0.35;
const hell = new THREE.DirectionalLight(0xffffff, 1.25); scene.add(hell);   // Kopflicht, folgt der Kamera
scene.add(new THREE.HemisphereLight(0xffffff, 0x303038, 0.2));
const kPersp = new THREE.PerspectiveCamera(30, 1, 0.5, 5000);
const kOrtho = new THREE.OrthographicCamera(-1, 1, 1, -1, -5000, 5000);
let kamera = kPersp;
const controls = new OrbitControls(kamera, canvas);
controls.enableDamping = false;
controls.zoomToCursor = true;
controls.addEventListener('change', () => (neuZeichnen = true));
// Steuerkreuz: die Ansicht leuchtet, solange die Kamera genau so blickt
let blickAlt = null;
function markiereAnsicht() {
  const r = kamera.position.clone().sub(controls.target).normalize();
  const n = Object.keys(S.ansichten).find(n => n[0] !== '_' && blickRichtung(n)?.distanceTo(r) < 0.02) || null;
  if (n === blickAlt) return; blickAlt = n;
  $('#blick-name').textContent = n ? ($(`#ansichten button[data-v="${n}"]`)?.title || n) : 'frei';
  document.querySelectorAll('#ansichten button[data-v]').forEach(b => b.classList.toggle('an', b.dataset.v === n));
}
const gA = new THREE.Group(), gB = new THREE.Group();
scene.add(gA, gB);
const ebene = new THREE.Plane(new THREE.Vector3(1, 0, 0), 0);
let neuZeichnen = true;

const FARBEN = [0xd8d0c4, 0x9fb7c9, 0xc9a98f, 0xa8c49a, 0xc4a0c0, 0xbfbfbf];
const SCHNITTFARBE = 0xb8574d;   // Schnittfläche: bewusst Ziegelrot, unabhängig vom Theme

const zebraShader = {
  uniforms: { uAnz: { value: 9.0 } },
  vertexShader: `
    #include <common>
    #include <clipping_planes_pars_vertex>
    varying vec3 vN; varying vec3 vW;
    void main() {
      #include <begin_vertex>
      #include <project_vertex>
      #include <clipping_planes_vertex>
      vN = normalize(mat3(modelMatrix) * normal);
      vW = (modelMatrix * vec4(position, 1.0)).xyz;
    }`,
  fragmentShader: `
    #include <common>
    #include <clipping_planes_pars_fragment>
    uniform float uAnz; uniform vec3 uBlick; uniform float uOrtho;
    varying vec3 vN; varying vec3 vW;
    void main() {
      #include <clipping_planes_fragment>
      vec3 n = normalize(vN);
      vec3 v = uOrtho > 0.5 ? uBlick : normalize(cameraPosition - vW);
      vec3 r = reflect(-v, n);
      float s = r.z * uAnz;
      float w = fwidth(s) * 0.8;
      float f = smoothstep(0.5 - w, 0.5 + w, abs(fract(s) - 0.5) * 2.0);
      float licht = 0.72 + 0.28 * max(dot(n, v), 0.0);
      gl_FragColor = vec4(mix(vec3(0.07), vec3(0.96), f) * licht, 1.0);
    }`,
};

function wahlFuer(datei) {
  // gewählte Farbe/Oberfläche eines Teils, aufgelöst gegen die Filament-Datenbank
  const w = S.farben[datei]; if (!w) return null;
  const fil = w.f && filament(w.f);
  if (fil) return { farbe: fil.farbe, farbe2: fil.farbe2, ob: fil.oberflaeche, name: fil.name };
  return w.farbe ? { farbe: w.farbe, ob: w.ob || 'glanz', name: 'frei' } : null;
}
// Schichtlinien: feine Rillen alle SCHICHT mm in z, als Normalenstörung (Flanken zeigen sie, Deckflächen nicht);
// blenden aus, wenn eine Schicht kleiner als ~2 Pixel wird (sonst Moiré).
const SCHICHT = 0.2;
function schichtLinien(m) {
  m.onBeforeCompile = sh => {
    sh.uniforms.uSchicht = { value: SCHICHT };
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying float vWz;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvWz = (modelMatrix * vec4(transformed, 1.0)).z;');
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying float vWz; uniform float uSchicht;')
      .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
        {
          float fw = fwidth(vWz) / uSchicht;
          float sicht = 1.0 - smoothstep(0.3, 0.7, fw);
          vec3 upV = normalize((viewMatrix * vec4(0.0, 0.0, 1.0, 0.0)).xyz);
          vec3 t = upV - normal * dot(upV, normal);
          normal = normalize(normal + t * sin(vWz / uSchicht * 6.2831853) * 0.45 * sicht);
        }`);
  };
  m.customProgramCacheKey = () => 'schicht';
  return m;
}
// Oberflächenstruktur ohne Netz (werkzeuge/struktur.py): Das STL ist glatt, daneben liegt die Formel. Gezeichnet als
// Normalenstörung aus ihrem Gradienten, Stärke je Eckpunkt aus dem .netz. Gleiche Formel wie struktur.wellen_wert:
// h = amp/√(n/2) · Σ (1 − 2√(sin²(kf_i·q + φ_i) + ε²)), Fläche um h nach innen -> Normale n + ∇h (tangential).
// Annahme: Teile werden im Cockpit nicht gedreht (Modellmatrix = Einheit), Gradient also in Weltkoordinaten.
function mitStruktur(mat, g) {
  const st = g?.userData.struktur;
  if (!st || st.art !== 'wellen' || !mat.isMeshStandardMaterial) return mat;
  const n = st.f.length, vor = mat.onBeforeCompile, vorKey = mat.customProgramCacheKey;
  const kf = st.k.map((k, i) => new THREE.Vector3(...k).multiplyScalar(st.f[i]));
  mat.onBeforeCompile = (sh, r) => {
    if (vor) vor.call(mat, sh, r);
    Object.assign(sh.uniforms, { uKf: { value: kf }, uPh: { value: st.ph }, uAmp: { value: st.amp / Math.sqrt(n / 2) },
      uEps: { value: st.eps }, uVersatz: { value: new THREE.Vector3(...(st.versatz || [0, 0, 0])) } });
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nattribute float staerke; varying float vSt; varying vec3 vObj;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvSt = staerke; vObj = position;');
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', `#include <common>
        #define STRUKTUR_N ${n}
        varying float vSt; varying vec3 vObj;
        uniform vec3 uKf[STRUKTUR_N]; uniform float uPh[STRUKTUR_N]; uniform float uAmp; uniform float uEps; uniform vec3 uVersatz;`)
      .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
        if (vSt > 0.002) {
          vec3 q = vObj - uVersatz, gr = vec3(0.0);
          for (int i = 0; i < STRUKTUR_N; i++) {
            float a = dot(uKf[i], q) + uPh[i], sn = sin(a);
            gr += (-2.0 * sn * cos(a) / sqrt(sn * sn + uEps * uEps)) * uKf[i];
          }
          gr *= uAmp * vSt;
          float sicht = 1.0 - smoothstep(0.35, 0.8, length(fwidth(vObj)) / 1.8);   // feiner als ~2 Pixel: ausblenden
          vec3 gv = (viewMatrix * vec4(gr, 0.0)).xyz;
          normal = normalize(normal + (gv - normal * dot(gv, normal)) * sicht);
        }`);
  };
  mat.customProgramCacheKey = () => (vorKey ? vorKey.call(mat) : '') + `|struktur${n}`;
  return mat;
}
function farbMaterial(w) {
  const o = S.oberflaechen[w.ob] || {};
  return schichtLinien(new THREE.MeshPhysicalMaterial({ color: new THREE.Color(w.farbe), roughness: o.roughness ?? 0.48, metalness: o.metalness ?? 0,
    clearcoat: o.clearcoat ?? 0, clearcoatRoughness: 0.35, sheen: o.sheen ?? 0, sheenRoughness: 0.6, sheenColor: new THREE.Color(w.farbe2 || '#ffffff'),
    transmission: o.transmission ?? 0, thickness: o.thickness ?? 0, ior: 1.5 }));
}
function material(seite, idx, datei) {
  const ghost = seite === 'B' && S.art === 'ueber' && S.A;
  if (ghost) return new THREE.MeshStandardMaterial({ color: 0xa47bff, transparent: true, opacity: 0.32, depthWrite: false, roughness: 0.6 });
  if (S.modus === 'zebra') {
    const m = new THREE.ShaderMaterial({ ...zebraShader, uniforms: { uAnz: { value: 4.5 }, uBlick: { value: new THREE.Vector3() }, uOrtho: { value: 0 } }, clipping: true });
    m.extensions = { derivatives: true };
    return m;
  }
  const w = S.modus === 'farbe' && wahlFuer(datei);
  if (w) return farbMaterial(w);
  return new THREE.MeshStandardMaterial({ color: FARBEN[idx % FARBEN.length], roughness: 0.48, metalness: 0.0 });
}

// ---------------------------------------------------------------- Laden
// Der Server liefert jedes STL als indiziertes Netz (.netz, werkzeuge/netz.py): gemeinsame Eckpunkte, an Kanten über 32°
// geteilt. Der Browser rechnet nur noch die Normalen. (Bis 07.12.2026: STL + toCreasedNormals, bei 10 Mio. Dreiecken 50 s.)
// Fällt der Weg aus, wird das STL wie früher geladen; ab GROSS Dreiecken dann ohne geknickte Normalen.
const GROSS = 1e6;                 // Dreiecke: ab hier keine Kanten-Darstellung, BVH erst bei Bedarf
const CACHE_MB = 1500;             // Geometrien im Speicher des Browsers, die zuletzt gebrauchten bleiben
const loader = new STLLoader();
const cache = new Map();   // url -> geometry

function ausNetz(buf) {
  const kopf = new DataView(buf, 0, 40);
  if (String.fromCharCode(...new Uint8Array(buf, 0, 4)) !== 'CNTZ' || ![1, 2].includes(kopf.getUint32(4, true))) throw new Error('kein .netz');
  const nv = kopf.getUint32(8, true), ni = kopf.getUint32(12, true);
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(buf, 40, nv * 3), 3));
  g.setIndex(new THREE.BufferAttribute(new Uint32Array(buf, 40 + nv * 12, ni), 1));
  // Version 2: Stärke der Oberflächenstruktur je Eckpunkt (werkzeuge/struktur.py)
  if (kopf.getUint32(4, true) === 2) g.setAttribute('staerke', new THREE.BufferAttribute(new Uint8Array(buf, 40 + nv * 12 + ni * 4, nv), 1, true));
  g.computeVertexNormals();
  return g;
}
function ausStl(buf) {
  let g = loader.parse(buf);
  g.deleteAttribute('normal');
  if (g.attributes.position.count / 3 < GROSS) g = toCreasedNormals(g, THREE.MathUtils.degToRad(32));
  else g.computeVertexNormals();
  return g;
}
const dreiecke = g => (g.index ? g.index.count : g.attributes.position.count) / 3;
const bytes = g => Object.values(g.attributes).reduce((s, a) => s + a.array.byteLength, g.index ? g.index.array.byteLength : 0);
function bvh(g) { if (!g.boundsTree) g.computeBoundsTree(); }

async function ladeGeometrie(projekt, pfad, mtime, struktur) {
  const weg = `${encodeURIComponent(projekt)}/${pfad.split('/').map(encodeURIComponent).join('/')}?t=${mtime}`;
  if (cache.has(weg)) { const g = cache.get(weg); cache.delete(weg); cache.set(weg, g); return g; }
  let g;
  try {
    const r = await fetch('/netz/' + weg);
    if (!r.ok) throw new Error(r.status);
    g = ausNetz(await r.arrayBuffer());
  } catch (e) {
    console.warn('netz', pfad, e);
    g = ausStl(await (await fetch('/f/' + weg)).arrayBuffer());
  }
  g.computeBoundingBox(); g.computeBoundingSphere();
  if (struktur && g.attributes.staerke) {
    const sp = pfad.replace(/[^/]+$/, struktur);
    try { g.userData.struktur = await (await fetch(`/f/${encodeURIComponent(projekt)}/${sp.split('/').map(encodeURIComponent).join('/')}?t=${mtime}`)).json(); } catch {}
  }
  // Große Netze: Suchbaum für Zeiger und Marken erst später (spart beim Laden ~4 s); im Bild für die Session gar nicht
  if (!NURBILD) { if (dreiecke(g) < GROSS) bvh(g); else setTimeout(() => bvh(g), 1500); }
  cache.set(weg, g);
  let summe = 0;
  for (const [k, w] of [...cache].reverse()) { summe += bytes(w); if (summe > CACHE_MB * 1e6 && k !== weg) cache.delete(k); }
  return g;
}

function version(name) { return S.info?.versionen.find(v => v.name === name) || null; }

const ladeLauf = { A: 0, B: 0 };
async function ladeSeite(seite) {
  const grp = seite === 'A' ? gA : gB;
  const v = version(S[seite]);
  const lauf = ++ladeLauf[seite];
  const neu = new THREE.Group();
  if (v) {
    const geos = await Promise.all(v.dateien.map(d => ladeGeometrie(S.projekt, `${v.pfad}/${d.name}`, d.mtime, d.struktur)));
    if (lauf !== ladeLauf[seite]) return;   // inzwischen wurde etwas anderes geladen
    // Farbe: größte Datei (Hauptkörper) immer Farbe 0, die übrigen der Reihe nach
    const rang = v.dateien.map((d, i) => i).sort((x, y) => v.dateien[y].groesse - v.dateien[x].groesse);
    v.dateien.forEach((d, i) => {
      const g = geos[i]; i = rang.indexOf(i);
      const m = new THREE.Mesh(g, mitStruktur(material(seite, i, d.name), g));
      const innen = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: SCHNITTFARBE, side: THREE.BackSide }));
      m.userData = { datei: d.name, pfad: `${v.pfad}/${d.name}`, idx: i, innen };
      m.add(innen);
      neu.add(m);
    });
  }
  grp.clear();
  neu.children.slice().forEach(c => grp.add(c));
  grp.userData.version = v;
  wendeAn();
}

function teileStandard(v) {
  // Ohne Vorgabe alle Teile. (Bis 26.11. nur größte Datei + Deckel/Attrappe – dann fehlten oft genau die relevanten Teile.)
  return new Set((v?.dateien || []).map(d => d.name));
}
// Teile-Auswahl wird je Version gemerkt (sonst schleppt eine Auswahl für Testteile sich in andere Versionen)
function teileFuer(name) { const t = ls.get(`teile:${S.projekt}:${name}`, null); return t ? new Set(t) : teileStandard(version(name)); }
function merkeTeile() { if (S.A) ls.set(`teile:${S.projekt}:${S.A}`, [...S.teile]); }

function wendeAn() {
  // Sichtbarkeit, Material, Schnitt, Kanten
  for (const [grp, seite] of [[gA, 'A'], [gB, 'B']]) {
    grp.visible = !!S[seite];
    for (const m of grp.children) {
      m.visible = S.teile.has(m.userData.datei);
      const alt = m.material; m.material = mitStruktur(material(seite, m.userData.idx, m.userData.datei), m.geometry); alt.dispose();
      const ghost = seite === 'B' && S.art === 'ueber';
      m.userData.innen.visible = !ghost;
      for (const mat of [m.material, m.userData.innen.material]) { mat.clippingPlanes = S.schnitt.achse ? [ebene] : []; mat.needsUpdate = true; }
      const zuGross = dreiecke(m.geometry) >= GROSS;
      if (S.modus === 'kanten' && !ghost && zuGross) status(T('Kanten bei sehr großen Netzen aus ({0})', m.userData.datei), true);
      if (S.modus === 'kanten' && !ghost && !zuGross) {
        if (!m.userData.kanten) {
          m.userData.kanten = new THREE.LineSegments(new THREE.EdgesGeometry(m.geometry, 28), new THREE.LineBasicMaterial({ color: 0x1a1a1a }));
          m.add(m.userData.kanten);
        }
        m.userData.kanten.visible = true;
        m.userData.kanten.material.clippingPlanes = S.schnitt.achse ? [ebene] : [];
        m.userData.kanten.material.needsUpdate = true;
      } else if (m.userData.kanten) m.userData.kanten.visible = false;
    }
  }
  setzeSchnitt();
  zeigeTeile(); zeigeInfo(); zeigeDruck();
  neuZeichnen = true;
}

function box(grp) {
  // Hüllquader aus dem fertigen boundingBox der Geometrie (Teile werden nicht gedreht). Bis 07.12.2026 „genau“
  // (expandByObject(m, true)): lief bei jedem Bild durch alle Eckpunkte, bei 5 Mio. Punkten ~1 s je Bild.
  const b = new THREE.Box3();
  for (const m of grp.children) if (m.visible) b.expandByObject(m);
  if (b.isEmpty()) for (const m of grp.children) b.expandByObject(m);
  return b;
}

// ---------------------------------------------------------------- Kamera
function blickRichtung(name) {
  const d = S.ansichten[name];
  return d ? new THREE.Vector3(...d).normalize() : null;
}

function einpassen(richtung) {
  const b = box(gA.children.length ? gA : gB);
  if (b.isEmpty()) return;
  const mitte = b.getCenter(new THREE.Vector3());
  const dir = richtung || kamera.position.clone().sub(controls.target).normalize();
  const vps = viewports();
  const asp = vps[0].w / vps[0].h;
  const halb = THREE.MathUtils.degToRad(kPersp.fov / 2), t = Math.tan(halb);
  // Ecken der Box im Kamerarahmen: Abstand so, dass alles mit Rand ins Bild passt
  const oben = Math.abs(dir.z) > 0.99 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(0, 0, 1);
  const re = new THREE.Vector3().crossVectors(oben, dir).normalize(), ob = new THREE.Vector3().crossVectors(dir, re);
  let dist = 0;
  for (let i = 0; i < 8; i++) {
    const c = new THREE.Vector3(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z).sub(mitte);
    const tiefe = c.dot(dir);
    dist = Math.max(dist, Math.abs(c.dot(ob)) / (t * 0.86) + tiefe, Math.abs(c.dot(re)) / (t * asp * 0.86) + tiefe);
  }
  controls.target.copy(mitte);
  kPersp.position.copy(mitte).addScaledVector(dir, dist);
  kOrtho.position.copy(kPersp.position);
  kOrtho.zoom = 1;
  kOrtho.userData.halbH = dist * Math.tan(halb);
  kamera.up.set(0, 0, 1);
  if (Math.abs(dir.z) > 0.99) kamera.up.set(0, 1, 0);
  kPersp.up.copy(kamera.up); kOrtho.up.copy(kamera.up);
  controls.update(); neuZeichnen = true;
}

function setzeKamera(k) {
  if (!k) return;
  controls.target.fromArray(k.target);
  kPersp.position.fromArray(k.position); kOrtho.position.fromArray(k.position);
  if (k.up) { kPersp.up.fromArray(k.up); kOrtho.up.fromArray(k.up); }
  if (k.ortho !== undefined && k.ortho !== S.ortho) wechsleProjektion(k.ortho, false);
  if (k.zoom) kOrtho.zoom = k.zoom;
  kOrtho.userData.halbH = kPersp.position.distanceTo(controls.target) * Math.tan(THREE.MathUtils.degToRad(kPersp.fov / 2));
  controls.update(); neuZeichnen = true;
}

function kameraZustand() {
  return { position: kamera.position.toArray().map(r2), target: controls.target.toArray().map(r2),
           up: kamera.up.toArray().map(r2), fov: kPersp.fov, ortho: S.ortho, zoom: kOrtho.zoom };
}
const r2 = v => Math.round(v * 100) / 100;

function wechsleProjektion(ortho, ui = true) {
  S.ortho = ortho;
  const von = kamera;
  kamera = ortho ? kOrtho : kPersp;
  kamera.position.copy(von.position); kamera.up.copy(von.up);
  if (ortho) kOrtho.userData.halbH = von.position.distanceTo(controls.target) * Math.tan(THREE.MathUtils.degToRad(kPersp.fov / 2));
  controls.object = kamera; controls.update();
  if (ui) setzeSeg('#proj', ortho ? 'ortho' : 'persp');
  neuZeichnen = true;
}

// ---------------------------------------------------------------- Darstellen
function viewports() {
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (S.B && S.art === 'neben') return [{ seite: 'A', x: 0, y: 0, w: Math.floor(w / 2), h }, { seite: 'B', x: Math.floor(w / 2), y: 0, w: w - Math.floor(w / 2), h }];
  return [{ seite: 'A', x: 0, y: 0, w, h }];
}

function stelleKamera(vp) {
  const asp = vp.w / vp.h;
  if (kamera.isPerspectiveCamera) kamera.aspect = asp;
  else { const hh = kOrtho.userData.halbH || 100; Object.assign(kOrtho, { left: -hh * asp, right: hh * asp, top: hh, bottom: -hh }); }
  kamera.updateProjectionMatrix();
}

const ueber = document.createElement('canvas');
ueber.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;pointer-events:none';
$('#buehne').appendChild(ueber);
const ctx = ueber.getContext('2d');

// Umgebungsverdeckung (GTAO aus den three.js-Addons): dunkelt Fugen, Ecken und Spalte ab.
// Nur bei einer Ansicht (nicht nebeneinander) und nicht im Zebra; ?ao=0 schaltet sie ab.
const AO = { an: url.get('ao') !== '0', k: {} };
function komponist() {
  const art = kamera.isPerspectiveCamera ? 'p' : 'o';
  let c = AO.k[art];
  if (!c) {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    const dpr = renderer.getPixelRatio();
    c = new EffectComposer(renderer, new THREE.WebGLRenderTarget(w * dpr, h * dpr, { type: THREE.HalfFloatType, samples: 4 })); c.setPixelRatio(renderer.getPixelRatio()); c.setSize(w, h);
    c.addPass(new RenderPass(scene, kamera));
    const g = new GTAOPass(scene, kamera, w, h);
    g.blendIntensity = 0.85;
    c.addPass(g); c.addPass(new OutputPass());
    c.gtao = g; AO.k[art] = c;
  }
  const d = box(gA).getSize(new THREE.Vector3()).length() || 100;
  c.gtao.updateGtaoMaterial({ radius: d * 0.035, thickness: d * 0.02, distanceFallOff: 1, scale: 1, samples: 16 });
  c.gtao.normalMaterial.clippingPlanes = S.schnitt.achse ? [ebene] : [];
  return c;
}
function groesse() {
  for (const c of Object.values(AO.k)) c.setSize(canvas.clientWidth, canvas.clientHeight);
  const w = canvas.clientWidth, h = canvas.clientHeight, dpr = renderer.getPixelRatio();
  renderer.setSize(w, h, false);
  ueber.width = w * dpr; ueber.height = h * dpr;
  neuZeichnen = true;
}
new ResizeObserver(groesse).observe($('#buehne'));

function zeichne() {
  const vps = viewports();
  hell.position.copy(kamera.position).sub(controls.target).normalize()
    .add(kamera.up.clone().multiplyScalar(0.6)).normalize().multiplyScalar(1000).add(controls.target);
  hell.target.position.copy(controls.target); hell.target.updateMatrixWorld();
  const blick = kamera.position.clone().sub(controls.target).normalize();
  scene.traverse(o => { if (o.material?.uniforms?.uBlick) { o.material.uniforms.uBlick.value.copy(blick); o.material.uniforms.uOrtho.value = S.ortho ? 1 : 0; } });
  if (AO.an && vps.length === 1 && S.modus !== 'zebra' && S.A) {
    stelleKamera(vps[0]); gA.visible = !!S.A; gB.visible = !!S.B;
    renderer.setScissorTest(false); renderer.setViewport(0, 0, canvas.clientWidth, canvas.clientHeight);
    // Hintergrund transparent lassen (sonst färbt das Tonemapping ihn dunkler); dahinter liegt die Farbe per CSS
    const bg = scene.background; scene.background = null; renderer.setClearColor(0x000000, 0);
    komponist().render();
    scene.background = bg; renderer.setScissorTest(true);
  } else for (const vp of vps) {
    stelleKamera(vp);
    const nebeneinander = vps.length === 2;
    gA.visible = !!S.A && (!nebeneinander || vp.seite === 'A');
    gB.visible = !!S.B && (!nebeneinander || vp.seite === 'B');
    renderer.setViewport(vp.x, 0, vp.w, vp.h); renderer.setScissor(vp.x, 0, vp.w, vp.h);
    renderer.render(scene, kamera);
  }
  zeichneUeber(vps);
  const ta = $('#titel-a'), tb = $('#titel-b');
  ta.textContent = vps.length === 2 ? S.A : ''; tb.textContent = vps.length === 2 ? S.B : '';
}

function proj(p, vp) {
  const v = new THREE.Vector3(...p).project(kamera);
  if (v.z > 1 || v.z < -1) return null;
  return [vp.x + (v.x + 1) / 2 * vp.w, (1 - v.y) / 2 * vp.h];
}

function zeichneUeber(vps) {
  const dpr = renderer.getPixelRatio();
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, ueber.width, ueber.height);
  const listen = [[S.marken, F.ich, '']];
  if (S.claudeZeigen && S.claude) listen.push([claudeMarken(), F.claude, 'C']);
  for (const vp of vps) {
    ctx.save(); ctx.beginPath(); ctx.rect(vp.x, 0, vp.w, vp.h); ctx.clip();
    for (const [liste, farbe, pre] of listen) {
      liste.forEach((m, i) => {
        stelleKamera(vp);
        const nr = pre + (i + 1);
        ctx.strokeStyle = farbe; ctx.fillStyle = farbe; ctx.lineWidth = 2.5; ctx.lineCap = ctx.lineJoin = 'round';
        if (m.typ === 'linie') {
          ctx.beginPath(); let erst = null;
          for (const p of m.punkte) { const q = proj(p, vp); if (!q) continue; if (!erst) { ctx.moveTo(...q); erst = q; } else ctx.lineTo(...q); }
          ctx.stroke(); if (erst) schild(erst[0], erst[1] - 6, nr, farbe);
        } else if (m.typ === 'punkt') {
          const q = proj(m.pos, vp); if (!q) return;
          ctx.beginPath(); ctx.arc(q[0], q[1], 4, 0, 7); ctx.fill();
          ctx.lineWidth = 2; ctx.strokeStyle = F.text; ctx.stroke();
          schild(q[0], q[1] - 9, m.text ? `${nr} ${m.text}` : nr, farbe);
        } else if (m.typ === 'mass') {
          const a = proj(m.a, vp), b = m.b ? proj(m.b, vp) : null; if (!a) return;
          ctx.beginPath(); ctx.arc(a[0], a[1], 3, 0, 7); ctx.fill();
          if (b) { ctx.setLineDash([5, 4]); ctx.beginPath(); ctx.moveTo(...a); ctx.lineTo(...b); ctx.stroke(); ctx.setLineDash([]);
                   ctx.beginPath(); ctx.arc(b[0], b[1], 3, 0, 7); ctx.fill();
                   schild((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 - 4, `${nr}  ${fmt(m.d)} mm`, F.mass); }
        }
      });
    }
    ctx.restore();
  }
  // laufender Strich
  if (S.strich) { ctx.strokeStyle = F.ich; ctx.lineWidth = 2.5; ctx.beginPath(); S.strich.pixel.forEach((p, i) => (i ? ctx.lineTo(...p) : ctx.moveTo(...p))); ctx.stroke(); }
}

function schild(x, y, text, farbe) {
  // Schild mit abgeschrägter Ecke (NeonCipher-Schnitt), Schrift JetBrains Mono
  ctx.font = `700 12px ${F.font}`;
  const w = ctx.measureText(text).width + 10, h = 18, l = x - w / 2, o = y - h - 1, c = 5;
  ctx.fillStyle = farbe; ctx.beginPath();
  ctx.moveTo(l + c, o); ctx.lineTo(l + w, o); ctx.lineTo(l + w, o + h - c); ctx.lineTo(l + w - c, o + h); ctx.lineTo(l, o + h); ctx.lineTo(l, o + c); ctx.closePath(); ctx.fill();
  ctx.fillStyle = F.text; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(text, x, o + h / 2 + 0.5);
}

function claudeMarken() {
  const c = S.claude || {};
  return [...(c.punkte || []).map(p => ({ typ: 'punkt', pos: p.pos, text: p.text || '' })),
          ...(c.linien || []).map(l => ({ typ: 'linie', punkte: l.punkte || l })),
          ...(c.masse || []).map(m => ({ typ: 'mass', a: m.a, b: m.b, d: new THREE.Vector3(...m.a).distanceTo(new THREE.Vector3(...m.b)) }))];
}

let fertigGemeldet = false;
function schleife() {
  requestAnimationFrame(schleife);
  if (!neuZeichnen) return;
  neuZeichnen = false;
  zeichne(); if (!NURBILD) markiereAnsicht();
  if (NURBILD && !fertigGemeldet && S.bereit) { fertigGemeldet = true; setTimeout(() => { document.title = 'FERTIG'; window.__fertig = true; }, 200); }
}

// ---------------------------------------------------------------- Schnitt
function setzeSchnitt() {
  const s = S.schnitt, b = box(gA.children.length ? gA : gB);
  $('#schnitt-pos').disabled = !s.achse; $('#schnitt-regler').hidden = !s.achse;
  if (!s.achse || b.isEmpty()) { $('#schnitt-wert').textContent = ''; return; }
  const i = 'xyz'.indexOf(s.achse);
  const lo = b.min.getComponent(i), hi = b.max.getComponent(i);
  const wert = s.wert !== undefined ? s.wert : lo + (hi - lo) * s.t;
  s.t = (wert - lo) / (hi - lo || 1); delete s.wert;
  $('#schnitt-pos').value = Math.round(s.t * 1000);
  // Standard: x/y behalten die größere Seite (Blick von links/vorne zeigt die Schnittfläche), z die untere
  const plus = (s.achse === 'z') === s.dreh;
  const n = new THREE.Vector3(); n.setComponent(i, plus ? 1 : -1);
  ebene.normal.copy(n); ebene.constant = plus ? -wert : wert;
  $('#schnitt-wert').textContent = `${s.achse} = ${fmt(wert)} mm`;
  neuZeichnen = true;
}
function schnittWert() { if (!S.schnitt.achse) return null; return { achse: S.schnitt.achse, wert: r2(Math.abs(ebene.normal.x + ebene.normal.y + ebene.normal.z) && -ebene.constant * (ebene.normal.x + ebene.normal.y + ebene.normal.z)), umkehren: S.schnitt.dreh }; }

// ---------------------------------------------------------------- Picking
const ray = new THREE.Raycaster();
function treffer(ev) {
  const r = canvas.getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top;
  const vp = viewports().find(v => x >= v.x && x < v.x + v.w) || viewports()[0];
  stelleKamera(vp);
  ray.setFromCamera(new THREE.Vector2((x - vp.x) / vp.w * 2 - 1, -(y / vp.h) * 2 + 1), kamera);
  const grp = vp.seite === 'B' ? gB : gA;
  const ziele = grp.children.filter(m => m.visible);
  ziele.forEach(m => bvh(m.geometry));
  const hits = ray.intersectObjects(ziele, false).filter(h => !S.schnitt.achse || ebene.distanceToPoint(h.point) >= -1e-3);
  return { px: [x, y], vp, hit: hits[0] || null };
}

function aufEbene(t) {
  // Punkt neben dem Modell: auf die Ebene durch das Drehzentrum, senkrecht zum Blick
  const n = kamera.position.clone().sub(controls.target).normalize();
  const pl = new THREE.Plane().setFromNormalAndCoplanarPoint(n, controls.target);
  const p = new THREE.Vector3();
  return ray.ray.intersectPlane(pl, p) ? p : null;
}

function weltPunkt(t) {
  if (t.hit) { const n = t.hit.face.normal.clone().transformDirection(t.hit.object.matrixWorld); return { p: t.hit.point.clone().addScaledVector(n, 0.2), n, aufModell: true }; }
  const p = aufEbene(t); return p ? { p, n: null, aufModell: false } : null;
}

let unten = null;
canvas.addEventListener('pointerdown', ev => {
  if (ev.button !== 0 || S.werkzeug === 'drehen') return;
  unten = { x: ev.clientX, y: ev.clientY };
  if (S.werkzeug === 'linie') {
    const t = treffer(ev); const w = weltPunkt(t);
    S.strich = { pixel: [t.px], punkte: w ? [w.p.toArray().map(r2)] : [], aufModell: w?.aufModell ? 1 : 0 };
    canvas.setPointerCapture(ev.pointerId);
  }
});
canvas.addEventListener('pointermove', ev => {
  if (S.strich) {
    const t = treffer(ev); const l = S.strich.pixel.at(-1);
    if (Math.hypot(t.px[0] - l[0], t.px[1] - l[1]) < 3) return;
    S.strich.pixel.push(t.px);
    const w = weltPunkt(t); if (w) { S.strich.punkte.push(w.p.toArray().map(r2)); S.strich.aufModell += w.aufModell ? 1 : 0; }
    neuZeichnen = true; return;
  }
  schwebe(ev);
});
canvas.addEventListener('pointerup', ev => {
  if (S.strich) {
    const s = S.strich; S.strich = null;
    if (s.punkte.length > 1) neueMarke({ typ: 'linie', punkte: s.punkte, aufModell: r2(s.aufModell / s.punkte.length), text: '' });
    neuZeichnen = true; return;
  }
  if (!unten || Math.hypot(ev.clientX - unten.x, ev.clientY - unten.y) > 4) return;
  unten = null;
  const t = treffer(ev);
  if (!t.hit) { status('kein Treffer am Modell'); return; }
  const w = weltPunkt(t), p = t.hit.point.toArray().map(r2);
  if (S.werkzeug === 'punkt') neueMarke({ typ: 'punkt', pos: p, normale: w.n.toArray().map(r2), teil: t.hit.object.userData.datei, seite: t.vp.seite, text: '' }, true);
  if (S.werkzeug === 'mass') {
    if (!S.massStart) { S.massStart = { typ: 'mass', a: p, text: '' }; S.marken.push(S.massStart); zeigeMarken(); }
    else { const m = S.massStart; S.massStart = null; m.b = p; m.d = r2(new THREE.Vector3(...m.a).distanceTo(new THREE.Vector3(...p))); zeigeMarken(); }
  }
  neuZeichnen = true;
});

let schwebeZeit = 0;
function schwebe(ev) {
  if (ev.buttons) return;                 // beim Drehen und Schieben keine Zeigersuche
  const jetzt = performance.now(); if (jetzt - schwebeZeit < 40) return; schwebeZeit = jetzt;
  const t = treffer(ev);
  S.hover = t.hit ? t.hit.point : null; zeigeInfo();
}

// ---------------------------------------------------------------- Marken
function neueMarke(m, fokus) { S.marken.push(m); zeigeMarken(fokus); neuZeichnen = true; }
const TYPNAME = { punkt: 'Punkt', linie: 'Linie', mass: 'Maß' };
function zeigeMarken(fokus) {
  const ol = $('#marken'); ol.innerHTML = '';
  S.marken.forEach((m, i) => {
    const li = document.createElement('li');
    const x = document.createElement('button'); x.className = 'x'; x.textContent = '×';
    x.onclick = () => { S.marken.splice(i, 1); if (m === S.massStart) S.massStart = null; zeigeMarken(); neuZeichnen = true; };
    const typ = document.createElement('span'); typ.className = 'typ';
    typ.textContent = T(TYPNAME[m.typ]) + (m.typ === 'mass' ? (m.d !== undefined ? `  ${fmt(m.d)} mm` : '  ' + T('…zweiter Punkt')) : '');
    const inp = document.createElement('input'); inp.value = m.text || ''; inp.placeholder = 'Anmerkung';
    inp.oninput = () => { m.text = inp.value; neuZeichnen = true; };
    li.append(x, typ, inp); ol.appendChild(li);
    if (fokus && i === S.marken.length - 1) setTimeout(() => inp.focus(), 0);
  });
  $('#marken-leer').hidden = S.marken.length > 0;
}

// ---------------------------------------------------------------- Senden
function bildDaten() {
  zeichne();
  const c = document.createElement('canvas'); c.width = canvas.width; c.height = canvas.height;
  const k = c.getContext('2d'); k.fillStyle = '#' + scene.background.getHexString(); k.fillRect(0, 0, c.width, c.height); k.drawImage(canvas, 0, 0); k.drawImage(ueber, 0, 0);
  return c.toDataURL('image/png');
}

$('#senden').onclick = async () => {
  const ansichtName = Object.keys(S.ansichten).find(n => n[0] !== '_' && blickRichtung(n)?.distanceTo(kamera.position.clone().sub(controls.target).normalize()) < 0.02) || null;
  const daten = {
    projekt: S.projekt, version: S.A, vergleich: S.B, vergleich_art: S.B ? S.art : null,
    teile: [...S.teile], modus: S.modus, kamera: kameraZustand(), ansicht: ansichtName, schnitt: schnittWert(),
    marken: S.marken.filter(m => m.typ !== 'mass' || m.b), notiz: $('#notiz').value.trim(), bild: bildDaten(),
  };
  if (DECK.an) {   // im Deck: in die Rückmeldung des Decks legen, der Mensch schickt ab (geht an die richtige Session)
    const ref = bezugJetzt();
    const fx = a => (a?.toArray ? a.toArray() : a || []).map(r2).join(', ');
    const mk = daten.marken.map(m => '- ' + (m.typ === 'punkt' ? T('Punkt ({0}){1}', fx(m.pos), m.teil ? T(' auf {0}', ohneStl(m.teil)) : '')
      : m.typ === 'mass' ? T('Maß {0} mm von ({1}) nach ({2})', fmt(m.d), fx(m.a), fx(m.b))
      : T('Linie, {0} Punkte, von ({1}) bis ({2})', m.punkte.length, fx(m.punkte[0]), fx(m.punkte.at(-1)))) + (m.text ? ` – ${m.text}` : '')).join('\n');
    const text = [daten.notiz, mk && T('Marken (mm):') + '\n' + mk].filter(Boolean).join('\n\n');
    const ok = await window.coopDeck.rueckmeldung({ text, refs: [{ ref, label: bezugLabel() }], bild: daten.bild });
    if (ok) { status('in die Rückmeldung gelegt', true); $('#notiz').value = ''; S.marken = []; zeigeMarken(); neuZeichnen = true; }
    else status('Reiter im Deck nach vorn holen, dann erneut senden', false, true);
    return;   // im Deck nie auf die Feedback-Datei ausweichen (ohne Klick und ohne Zuordnung zur Session)
  }
  const r = await fetch(`/api/feedback/${encodeURIComponent(S.projekt)}`, { method: 'POST', body: JSON.stringify(daten) });
  const j = await r.json();
  if (j.ok) { status(`gesendet ${j.id.slice(9, 11)}:${j.id.slice(11, 13)}`, true); $('#notiz').value = ''; S.marken = []; zeigeMarken(); neuZeichnen = true; await ladeInfo(); }
  else status('Senden fehlgeschlagen');
};

// ---------------------------------------------------------------- UI
function setzeSeg(sel, v) {
  document.querySelectorAll(`${sel} button`).forEach(b => {
    const an = b.dataset.v === v; b.classList.toggle('an', an);
    b.setAttribute(b.getAttribute('role') === 'tab' ? 'aria-selected' : 'aria-pressed', an);
  });
}
function seg(sel, fn) { document.querySelectorAll(`${sel} button`).forEach(b => b.onclick = () => { setzeSeg(sel, b.dataset.v); fn(b.dataset.v); }); }

let statusZeit;
function status(t, frisch, fehler) { const s = $('#status'); s.textContent = t; s.classList.toggle('frisch', !!frisch); s.classList.toggle('fehler', !!fehler); clearTimeout(statusZeit); if (frisch) statusZeit = setTimeout(() => s.classList.remove('frisch'), 2500); }

function alter(mtime) {
  const s = Date.now() / 1000 - mtime;
  if (s < 90) return 'gerade';
  if (s < 3600) return `${Math.round(s / 60)} min`;
  const d = new Date(mtime * 1000);
  return s < 86400 ? d.toLocaleTimeString(LOKAL, { hour: '2-digit', minute: '2-digit' }) : d.toLocaleDateString(LOKAL, { day: '2-digit', month: '2-digit' });
}

function zeigeVersionen() {
  const el = $('#versionen'); el.innerHTML = '';
  // neueste oben; die gewählte Version wird in den sichtbaren Bereich geholt
  for (const v of [...S.info.versionen].reverse()) {
    const d = document.createElement('button'); d.type = 'button';
    d.className = 'eintrag' + (v.name === S.A ? ' an' : '') + (v.name === S.B ? ' b' : '');
    if (v.name === S.A) d.setAttribute('aria-current', 'true');
    d.innerHTML = `<span class="name"></span><span class="zeit">${alter(v.mtime)}</span>`;
    d.firstChild.textContent = v.name;
    d.title = 'Klick: zeigen.  Alt-Klick: als Vergleich (B)';
    d.onclick = ev => { if (ev.altKey) waehleB(v.name === S.B ? '' : v.name); else waehleA(v.name); };
    el.appendChild(d);
  }
  el.querySelector('.an')?.scrollIntoView({ block: 'nearest' });
  const sel = $('#vergleich'); const alt = S.B || '';
  sel.innerHTML = '<option value="">aus</option>' + S.info.versionen.filter(v => v.name !== S.A).map(v => `<option>${v.name}</option>`).join('');
  sel.value = alt;
}

const ATTRAPPE = /attrappe/i;
let teilAnker = null;      // zuletzt geklicktes Teil, Anfang eines Bereichs mit Umschalt
function zeigeTeile() {
  const v = version(S.A) || version(S.B); const el = $('#teile'); el.innerHTML = '';
  if (!v) return;
  const namen = [...new Set([...(version(S.A)?.dateien || []), ...(version(S.B)?.dateien || [])].map(d => d.name))];
  // Attrappen (Fremdteile zur Anschauung, „attrappe“ im Dateinamen) stehen in einer eigenen Gruppe.
  const gruppen = [['Druckteile', namen.filter(n => !ATTRAPPE.test(n))], ['Attrappen', namen.filter(n => ATTRAPPE.test(n))]].filter(g => g[1].length);
  const folge = gruppen.flatMap(g => g[1]);
  const fertig = () => { merkeTeile(); wendeAn(); zeigeTeile(); };
  el.title = 'Umschalt-Klick: alle dazwischen · Alt-Klick: nur dieses Teil';
  for (const [titel, liste] of gruppen) {
    if (namen.length > 1) {
      const an = liste.filter(n => S.teile.has(n)).length;
      const k = document.createElement('label'); k.className = 'gruppe';
      k.innerHTML = '<input type="checkbox"><span></span><span class="anz"></span>';
      k.children[0].checked = an === liste.length; k.children[0].indeterminate = an > 0 && an < liste.length;
      k.children[1].textContent = gruppen.length > 1 ? titel : 'alle'; k.children[2].textContent = `${an}/${liste.length}`;
      k.onclick = e => { e.preventDefault(); for (const n of liste) an === liste.length ? S.teile.delete(n) : S.teile.add(n); teilAnker = null; fertig(); };
      el.appendChild(k);
    }
  liste.forEach(n => {
    const rang = v.dateien.map((d, j) => j).sort((x, y) => v.dateien[y].groesse - v.dateien[x].groesse);
    const idx = Math.max(rang.indexOf(v.dateien.findIndex(d => d.name === n)), 0) % FARBEN.length;
    const l = document.createElement('label');
    l.innerHTML = `<input type="checkbox" ${S.teile.has(n) ? 'checked' : ''}><button type="button" class="farbe" title="Farbe und Oberfläche"></button><span>${n.replace(/\.stl$/, '')}</span>`;
    const w = wahlFuer(n), fb = l.querySelector('.farbe');
    fb.style.background = w ? (w.farbe2 ? `linear-gradient(135deg, ${w.farbe} 50%, ${w.farbe2} 50%)` : w.farbe) : '#' + FARBEN[idx].toString(16).padStart(6, '0');
    fb.classList.toggle('gewaehlt', !!w);
    fb.onclick = e => { e.preventDefault(); e.stopPropagation(); farbWahl(n, fb); };
    l.onclick = e => {
      e.preventDefault();
      const i = folge.indexOf(n), j = folge.indexOf(teilAnker);
      if (e.altKey) {                                    // nur dieses Teil; noch einmal: wieder alle
        const allein = S.teile.size === 1 && S.teile.has(n);
        S.teile = new Set(allein ? folge : [n]);
      } else if (e.shiftKey && j >= 0 && j !== i) {      // Bereich: alle dazwischen wie das zuletzt geklickte
        const an = S.teile.has(teilAnker);
        for (const m of folge.slice(Math.min(i, j), Math.max(i, j) + 1)) an ? S.teile.add(m) : S.teile.delete(m);
      } else S.teile.has(n) ? S.teile.delete(n) : S.teile.add(n);
      teilAnker = n; fertig();
    };
    el.appendChild(l);
  });
  }
}

function zeigeInfo() {
  const b = box(gA.children.length ? gA : gB);
  // Lage-Leiste: Messwerte in Mulden (NeonCipher Readout)
  const el = $('#info'); el.innerHTML = '';
  const anzeige = (label, wert, aktiv) => {
    const d = document.createElement('div'); d.className = 'nc-readout' + (aktiv ? ' nc-readout--active' : '');
    d.innerHTML = '<span class="nc-readout__label"></span><span class="nc-readout__value"></span>';
    d.children[0].textContent = label; d.children[1].textContent = wert; el.appendChild(d);
  };
  if (b.isEmpty()) return;
  const s = b.getSize(new THREE.Vector3());
  anzeige('Version', S.A || S.B);
  anzeige('B × T × H  mm', `${fmt(s.x)} × ${fmt(s.y)} × ${fmt(s.z)}`);
  // Druckwerte stehen im Reiter „Druck“; hier steht immer die Zeigerkachel (feste Breite, die Leiste springt nicht)
  anzeige('Zeiger  x y z', S.hover ? `${fmt(S.hover.x)}  ${fmt(S.hover.y)}  ${fmt(S.hover.z)}` : '—', !!S.hover);
  el.lastChild.classList.add('zeiger');
}

async function waehleA(name, { kameraHalten = true } = {}) {
  const ersteMal = !gA.children.length;
  S.A = name; if (S.B === name) S.B = null;
  ls.set(`version:${S.projekt}`, name);
  S.teile = teileFuer(name);
  if (url.get('teile') && !S.urlTeile) { S.urlTeile = true; S.teile = new Set(url.get('teile').split(',').map(n => /\.stl$/i.test(n) ? n : n + '.stl')); }
  zeigeVersionen(); zeigeTeile();
  status('lade ' + name);
  await ladeSeite('A');
  if (S.B) await ladeSeite('B'); else gB.clear();
  if (ersteMal || !kameraHalten) einpassen(blickRichtung('schraeg'));
  status(`${name}  ${alter(version(name)?.mtime || 0)}`);
}
async function waehleB(name) {
  S.B = name || null; zeigeVersionen();
  await ladeSeite('B'); groesse();
}

async function ladeInfo() {
  S.info = await (await fetch(`/api/projekt/${encodeURIComponent(S.projekt)}`)).json();
  $('#p-blatt').innerHTML = S.info.blatt ? marked.parse(S.info.blatt) : '<p class="hinweis">Kein PROJEKT.md</p>';
  zeigeVerlauf();
  zeigeMessen();
  pruefeClaude();
}

// ---------------------------------------------------------------- Messblätter
// Claude legt cockpit/messen/<id>.json an: {titel, wozu, skizze: "<svg>…", masse: [{key, label, hinweis, einheit, annahme, wert}]}
// Maße in der Skizze: <g data-mass="a"> mit Maßlinie (.ml), Hilfslinien (.hl), Kreis (.bu) und Buchstabe.
const entwurf = {};          // nicht abgeschickte Eingaben je Blatt, überlebt Neuladen der Liste
function zahl(t) { const v = parseFloat(String(t).replace(',', '.')); return isFinite(v) ? v : null; }
function zeigeMessen() {
  const el = $('#p-messen'); el.innerHTML = '';
  el.appendChild(msLeiste());
  const liste = S.info.messen || [];
  const offen = liste.filter(b => !b.eingetragen);
  $('#messen-zahl').hidden = !offen.length; $('#messen-zahl').textContent = offen.length;
  if (!liste.length) { el.insertAdjacentHTML('beforeend', '<p class="hinweis">Kein Messblatt. Wenn die Session Maße braucht, erscheint hier eine Skizze mit Feldern.</p>'); return; }
  for (const b of [...offen, ...liste.filter(b => b.eingetragen)]) el.appendChild(messblatt(b));
}
function messblatt(b) {
  const d = document.createElement('div'); d.className = 'mblatt' + (b.eingetragen ? '' : ' offen'); d.dataset.blatt = b.id;
  const e = entwurf[b.id] ||= {};
  d.innerHTML = `<div class="kopf"><span></span><span class="zeit">${(b.erstellt || '').replace('T', ' ').slice(5, 16)}</span></div>
    <div class="wozu"></div><div class="skizze" title="Klick: groß">${b.skizze || ''}</div><div class="felder"></div>`;
  d.querySelector('.kopf span').textContent = b.titel || b.id;
  d.querySelector('.wozu').textContent = b.wozu || '';
  const svg = d.querySelector('.skizze svg');
  const felder = d.querySelector('.felder');
  const inputs = [];
  const fokus = key => {
    felder.querySelectorAll('.mfeld').forEach(f => f.classList.toggle('an', f.dataset.key === key));
    const gross = $('#skizze-gross svg');
    for (const s of [svg, gross?.dataset.blatt === b.id ? gross : null]) {
      if (!s) continue;
      s.classList.toggle('fokus', !!key);
      s.querySelectorAll('[data-mass]').forEach(g => g.classList.toggle('hl-an', g.dataset.mass === key));
    }
  };
  const markiereFertig = () => { if (svg) svg.querySelectorAll('[data-mass]').forEach(g => { const i = inputs.find(i => i.dataset.key === g.dataset.mass); g.classList.toggle('fertig', !!(i && zahl(i.value) !== null)); }); };
  (b.masse || []).forEach((m, n) => {
    const f = document.createElement('div'); f.className = 'mfeld'; f.dataset.key = m.key;
    f.innerHTML = `<span class="bu"></span><span class="was"><span></span><small></small></span><input inputmode="decimal" autocomplete="off"><span class="eh"></span>`;
    f.querySelector('.bu').textContent = m.key.toUpperCase();
    f.querySelector('.was span').textContent = m.label;
    f.querySelector('.was small').textContent = [m.hinweis, m.annahme != null ? T('bisher angenommen {0}', komma(m.annahme)) : ''].filter(Boolean).join(' · ');
    f.querySelector('.eh').textContent = m.einheit || 'mm';
    const i = f.querySelector('input'); i.dataset.key = m.key;
    i.value = e[m.key] ?? (m.wert != null ? komma(m.wert) : '');
    i.classList.toggle('gesetzt', zahl(i.value) !== null);
    i.onfocus = () => { fokus(m.key); MS.letzt = { blatt: b.id, key: m.key }; };
    i.onblur = () => setTimeout(() => { if (!d.contains(document.activeElement)) fokus(null); }, 50);
    i.oninput = () => { e[m.key] = i.value; i.classList.toggle('gesetzt', zahl(i.value) !== null); markiereFertig(); };
    i.onkeydown = ev => { if (ev.key === 'Enter') { ev.preventDefault(); (inputs[n + 1] || d.querySelector('button.haupt')).focus(); } };
    inputs.push(i); felder.appendChild(f);
  });
  if (svg) {
    svg.dataset.blatt = b.id;
    svg.querySelectorAll('[data-mass]').forEach(g => {
      g.onclick = ev => { ev.stopPropagation(); inputs.find(i => i.dataset.key === g.dataset.mass)?.focus(); };
      g.onmouseenter = () => fokus(g.dataset.mass); g.onmouseleave = () => fokus(felder.querySelector('input:focus')?.dataset.key || null);
    });
  }
  d.querySelector('.skizze').onclick = () => {
    const g = $('#skizze-gross'); g.innerHTML = '<div class="kopf"></div><div></div>';
    g.firstChild.textContent = b.titel || ''; g.children[1].innerHTML = b.skizze || '';
    const s2 = g.querySelector('svg'); if (s2) s2.dataset.blatt = b.id;
    s2?.querySelectorAll('[data-mass]').forEach(gm => gm.onclick = ev => { ev.stopPropagation(); g.hidden = true; inputs.find(i => i.dataset.key === gm.dataset.mass)?.focus(); });
    g.hidden = false; g.onclick = () => { g.hidden = true; };
  };
  markiereFertig();
  const notiz = document.createElement('textarea'); notiz.className = 'nc-input'; notiz.placeholder = 'Anmerkung (optional)'; notiz.value = e._notiz ?? b.anmerkung ?? b.notiz_christian ?? '';
  notiz.oninput = () => { e._notiz = notiz.value; };
  const knopf = document.createElement('button'); knopf.type = 'button'; knopf.className = 'nc-btn haupt'; knopf.textContent = b.eingetragen ? 'Erneut eintragen' : 'Eintragen';
  knopf.onclick = async () => {
    const werte = {}; for (const i of inputs) { const v = zahl(i.value); if (v !== null) werte[i.dataset.key] = v; }
    if (!Object.keys(werte).length) { status('Noch kein Wert eingetragen', true); inputs[0]?.focus(); return; }
    knopf.disabled = true;
    const r = await fetch(`/api/messen/${encodeURIComponent(S.projekt)}/${encodeURIComponent(b.id)}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ werte, notiz: notiz.value }) });
    knopf.disabled = false;
    if (r.ok) { delete entwurf[b.id]; status(T('{0} Maße an die Session', Object.keys(werte).length), true); await ladeInfo(); }
    else status('Eintragen fehlgeschlagen', true);
  };
  d.append(notiz, knopf);
  if (b.eingetragen) { const t = document.createElement('div'); t.className = 'erledigt'; t.textContent = `eingetragen ${b.eingetragen.replace('T', ' ').slice(5, 16)}`; d.appendChild(t); }
  return d;
}

// ---------------------------------------------------------------- Messschieber (Bluetooth, meldet sich als Tastatur)
// Er tippt den Wert in wenigen Millisekunden, meist mit Enter oder Tab danach. Ein solcher Schwall gilt als Messwert:
// er landet im aktiven Feld des Messblatts, sonst im zuletzt gewählten, sonst im ersten leeren; danach geht es zum nächsten Feld.
// Gelesen werden die physischen Tasten (e.code): im deutschen Layout käme das Minus sonst als „ß“ an.
const MS = { buf: [], gaps: [], t: -1e9, letzt: null, wert: null, roh: '', ms: 0, zeit: null, uhr: null };
const MS_GAP = 90;           // ms zwischen zwei Zeichen; schneller tippt kein Mensch drei Zeichen am Stück
const msZeichen = c => /^(Digit|Numpad)\d$/.test(c) ? c.slice(-1) : ['Period', 'NumpadDecimal', 'Comma'].includes(c) ? '.' : ['Minus', 'NumpadSubtract'].includes(c) ? '-' : null;
addEventListener('keydown', ev => {
  if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
  const z = msZeichen(ev.code), jetzt = ev.timeStamp;
  if (z) {
    if (jetzt - MS.t > MS_GAP) { MS.buf = []; MS.gaps = []; } else MS.gaps.push(jetzt - MS.t);
    MS.buf.push(z); MS.t = jetzt;
    clearTimeout(MS.uhr); MS.uhr = setTimeout(() => msFertig(''), MS_GAP * 2);
    return;
  }
  if (['Enter', 'NumpadEnter', 'Tab'].includes(ev.code) && MS.buf.length && jetzt - MS.t < MS_GAP) {
    clearTimeout(MS.uhr); MS.gaps.push(jetzt - MS.t);
    if (msFertig(ev.code === 'Tab' ? ' ⇥' : ' ⏎')) { ev.preventDefault(); ev.stopImmediatePropagation(); }
  }
}, true);
function msZiel() {
  const a = document.activeElement;
  if (a?.matches('.mfeld input')) return a;
  if (a?.matches('input, textarea, select, [contenteditable="true"]')) return undefined;   // fremdes Feld: dort tippt er wie eine Tastatur
  const p = $('#p-messen'), l = MS.letzt;
  return (l && p.querySelector(`.mblatt[data-blatt="${CSS.escape(l.blatt)}"] .mfeld[data-key="${CSS.escape(l.key)}"] input`))
    || p.querySelector('.mblatt.offen .mfeld input:not(.gesetzt)') || null;
}
function msFertig(ende) {
  const roh = MS.buf.join(''), gaps = MS.gaps; MS.buf = []; MS.gaps = [];
  if (roh.length < 3 || !gaps.length || Math.max(...gaps) >= MS_GAP) return false;
  const v = zahl(roh); if (v === null) return false;
  const ziel = msZiel(); if (ziel === undefined) return false;
  Object.assign(MS, { wert: v, roh: roh + ende, ms: Math.round(Math.max(...gaps)), zeit: new Date() });
  if (ziel) {
    if ($('#p-messen').hidden) zeigeReiter('messen');
    ziel.value = komma(v); ziel.dispatchEvent(new Event('input'));
    const f = ziel.closest('.mfeld'); f.classList.remove('frisch'); void f.offsetWidth; f.classList.add('frisch');
    const blatt = ziel.closest('.mblatt'), alle = [...blatt.querySelectorAll('.mfeld input')], nach = alle[alle.indexOf(ziel) + 1];
    if (nach) nach.focus(); else { blatt.querySelector('button.haupt')?.focus(); MS.letzt = null; }
    status(T('Messschieber: {0} mm in {1}', komma(v), ziel.dataset.key.toUpperCase()), true);
  } else status(T('Messschieber: {0} mm, kein offenes Feld', komma(v)), true);
  msAnzeige(true);
  return true;
}
function msLeiste() {
  const d = document.createElement('div'); d.id = 'ms-leiste';
  d.title = 'Bluetooth-Messschieber: Taste am Gerät drücken. Der Wert geht ins gewählte Feld, dann weiter zum nächsten.';
  d.innerHTML = '<span class="name">Messschieber</span><span class="wert"></span><span class="eh">mm</span><span class="roh"></span>';
  requestAnimationFrame(() => msAnzeige(false)); return d;
}
function msAnzeige(neu) {
  const d = $('#ms-leiste'); if (!d) return;
  d.classList.toggle('da', !!MS.zeit);
  d.querySelector('.wert').textContent = MS.wert != null ? komma(MS.wert) : '–';
  d.querySelector('.roh').textContent = MS.zeit ? `${MS.roh} · ${MS.ms} ms · ${MS.zeit.toTimeString().slice(0, 8)}` : T('Taste am Messschieber drücken');
  if (neu) { d.classList.remove('frisch'); void d.offsetWidth; d.classList.add('frisch'); }
}

function zeigeVerlauf() {
  const el = $('#p-verlauf'); el.innerHTML = '';
  if (!S.info.feedback.length) el.innerHTML = '<p class="hinweis">Noch nichts gesendet.</p>';
  for (const f of S.info.feedback) {
    const d = document.createElement('div'); d.className = 'fb';
    d.innerHTML = `<div class="kopf"><span>${f.version || ''}</span><span>${(f.zeit || '').replace('T', ' ').slice(5, 16)}</span></div>
      <div></div>${f.bild ? `<img loading="lazy" src="/f/${encodeURIComponent(S.projekt)}/${f.bild}">` : ''}`;
    d.children[1].textContent = f.notiz || '';
    d.title = 'Klick: zu diesem Blick zurück';
    d.onclick = async () => {
      const j = await (await fetch(`/f/${encodeURIComponent(S.projekt)}/cockpit/feedback/${f.id}.json`)).json();
      await uebernimm(j, false);
    };
    el.appendChild(d);
  }
}

async function uebernimm(z, alsClaude) {
  // Zustand aus ansicht.json (Claude) oder Feedback übernehmen
  if (z.modus) { S.modus = z.modus; setzeSeg('#modus', z.modus); }
  if (z.vergleich_art) { S.art = z.vergleich_art; setzeSeg('#vergleich-art', S.art); }
  const vorher = [S.A, S.B, gA.userData.version, gB.userData.version];
  if (z.vergleich !== undefined) S.B = z.vergleich || null;
  if (z.version && z.version !== S.A) await waehleA(z.version);
  if (z.teile) { S.teile = new Set(z.teile); merkeTeile(); }
  else if (alsClaude) { S.teile = teileStandard(version(S.A)); merkeTeile(); }
  if (z.farben) { const { '*': alle, ...je } = z.farben; if (alle) for (const d of version(S.A)?.dateien || []) S.farben[d.name] = { ...alle }; Object.assign(S.farben, je); merkeFarben(); if (!z.modus) { S.modus = 'farbe'; setzeSeg('#modus', 'farbe'); } }
  const gleich = vorher[0] === S.A && vorher[1] === S.B && vorher[2] === version(S.A) && (!S.B || vorher[3] === version(S.B));
  if (!gleich) { await ladeSeite('A'); if (S.B) await ladeSeite('B'); else gB.clear(); }
  zeigeVersionen();
  if (z.schnitt) { S.schnitt = { achse: z.schnitt.achse, dreh: !!z.schnitt.umkehren, wert: z.schnitt.wert, t: .5 }; setzeSeg('#schnitt-achse', z.schnitt.achse); $('#schnitt-dreh').checked = S.schnitt.dreh; }
  else if (z.schnitt === null) { S.schnitt = { achse: '', t: .5, dreh: false }; setzeSeg('#schnitt-achse', ''); }
  wendeAn(); groesse();
  if (z.kamera) setzeKamera(z.kamera);
  else if (z.ansicht) einpassen(blickRichtung(z.ansicht));
  if (!alsClaude && z.marken) { S.marken = z.marken; zeigeMarken(); }
  neuZeichnen = true;
}

function pruefeClaude() {
  const a = S.info.ansicht;
  S.claude = a;
  if (!a || NURBILD) return;
  const gesehen = ls.get(`claude:${S.projekt}`, '');
  if (a.zeit && a.zeit !== gesehen) {
    $('#claude-text').textContent = a.notiz || 'neue Ansicht';
    $('#claude-banner').hidden = false;
  }
}
$('#claude-zeigen').onclick = async () => { S.claudeZeigen = true; await uebernimm(S.claude, true); ls.set(`claude:${S.projekt}`, S.claude.zeit); };
$('#claude-weg').onclick = () => { $('#claude-banner').hidden = true; ls.set(`claude:${S.projekt}`, S.claude?.zeit); };

function neueste() { const v = S.info.versionen.filter(v => v.name !== '(ausgabe)'); return v.length ? v.reduce((a, b) => (b.mtime > a.mtime ? b : a)).name : S.info.versionen[0]?.name; }

async function waehleProjekt(name) {
  S.projekt = name; ls.set('projekt', name);
  await ladeProjektFarben(name);
  gA.clear(); gB.clear(); S.B = null; S.marken = []; zeigeMarken();
  await ladeInfo();
  const gemerkt = ls.get(`version:${name}`, null);
  const start = url.get('version') || ($('#folgen').checked ? neueste() : (version(gemerkt) ? gemerkt : neueste()));
  S.teile = new Set();
  if (url.get('vergleich')) S.B = url.get('vergleich');
  if (start) await waehleA(start, { kameraHalten: false });
}

// Bedienelemente
seg('#modus', v => { S.modus = v; ls.set('modus', v); wendeAn(); });
seg('#proj', v => wechsleProjektion(v === 'ortho', false));
seg('#vergleich-art', v => { S.art = v; ladeSeite('B').then(groesse); });
seg('#schnitt-achse', v => { S.schnitt.achse = v; S.schnitt.t = 0.5; wendeAn(); });
seg('#werkzeug', v => { setzeWerkzeug(v); schliesseKreis(); });
function zeigeReiter(v) { setzeSeg('#reiter', v); $('#app').classList.toggle('breit', v === 'messen'); requestAnimationFrame(() => { groesse(); neuZeichnen = true; }); for (const p of ['senden', 'druck', 'messen', 'blatt', 'verlauf']) $(`#p-${p}`).hidden = p !== v; }
seg('#reiter', zeigeReiter);
$('#schnitt-pos').oninput = e => { S.schnitt.t = e.target.value / 1000; setzeSchnitt(); };
$('#schnitt-dreh').onchange = e => { S.schnitt.dreh = e.target.checked; setzeSchnitt(); };
$('#vergleich').onchange = e => waehleB(e.target.value);
$('#projekt').onchange = e => waehleProjekt(e.target.value);
$('#leeren').onclick = () => { schliesseKreis(); S.marken = []; S.massStart = null; S.claudeZeigen = false; zeigeMarken(); neuZeichnen = true; };
$('#folgen').checked = ls.get('folgen', true);
$('#folgen').onchange = e => ls.set('folgen', e.target.checked);

function setzeWerkzeug(v) {
  S.werkzeug = v; setzeSeg('#werkzeug', v);
  controls.enableRotate = v === 'drehen';
  controls.mouseButtons.LEFT = v === 'drehen' ? THREE.MOUSE.ROTATE : null;
  $('#buehne').classList.toggle('zeichnen', v !== 'drehen');
  const b = $(`#werkzeug button[data-v="${v}"]`);
  $('#werkzeug-ic').style.cssText = b.querySelector('.ic').style.cssText; $('#werkzeug-kbd').textContent = b.querySelector('kbd').textContent;
  $('#werkzeug-knopf').setAttribute('aria-label', 'Werkzeug: ' + b.dataset.name);
  S.massStart = null;
}

// ---------------------------------------------------------------- Kreismenü
// Rechtsklick ohne Ziehen (Ziehen mit rechts bleibt Schieben) oder Klick auf den Werkzeugknopf
const KREIS_R = 76;
{
  const teile = [...document.querySelectorAll('#werkzeug button'), $('#leeren')];
  teile.forEach((b, i) => {   // Drehen oben, dann im Uhrzeigersinn
    const w = -Math.PI / 2 + i * 2 * Math.PI / teile.length;
    b.style.left = `${108 + KREIS_R * Math.cos(w)}px`; b.style.top = `${108 + KREIS_R * Math.sin(w)}px`;
    const zeig = () => ($('#kreis-text').textContent = b.dataset.name), weg = () => ($('#kreis-text').textContent = $('#werkzeug .an')?.dataset.name || '');
    b.addEventListener('pointerenter', zeig); b.addEventListener('focus', zeig);
    b.addEventListener('pointerleave', weg); b.addEventListener('blur', weg);
  });
}
function oeffneKreis(x, y) {   // x, y relativ zur Bühne
  const r = $('#buehne').getBoundingClientRect(), k = $('#kreis');
  k.style.left = `${Math.min(Math.max(x, 110), r.width - 110)}px`; k.style.top = `${Math.min(Math.max(y, 110), r.height - 110)}px`;
  $('#kreis-text').textContent = $('#werkzeug .an')?.dataset.name || '';
  k.hidden = false; $('#werkzeug-knopf').setAttribute('aria-expanded', 'true');
  $('#werkzeug .an')?.focus({ preventScroll: true });
}
function schliesseKreis() { $('#kreis').hidden = true; $('#werkzeug-knopf').setAttribute('aria-expanded', 'false'); }
let rechtsUnten = null;
canvas.addEventListener('pointerdown', ev => { if (ev.button === 2) rechtsUnten = { x: ev.clientX, y: ev.clientY }; }, true);
canvas.addEventListener('contextmenu', ev => ev.preventDefault());
addEventListener('pointerup', ev => {
  if (ev.button !== 2 || !rechtsUnten) return;
  const d = Math.hypot(ev.clientX - rechtsUnten.x, ev.clientY - rechtsUnten.y); rechtsUnten = null;
  if (d > 5) return;
  const r = $('#buehne').getBoundingClientRect(); oeffneKreis(ev.clientX - r.left, ev.clientY - r.top);
});
$('#werkzeug-knopf').onclick = () => {
  if (!$('#kreis').hidden) return schliesseKreis();
  const r = $('#buehne').getBoundingClientRect(), k = $('#werkzeug-knopf').getBoundingClientRect();
  oeffneKreis(k.left - r.left + k.width / 2, k.top - r.top + k.height / 2);
};
addEventListener('pointerdown', ev => { if (!$('#kreis').hidden && !ev.target.closest('#kreis, #werkzeug-knopf')) schliesseKreis(); }, true);

// Steuerkreuz einklappen
function klappeBlick(zu) { $('#blick').classList.toggle('zu', zu); $('#blick-kopf').setAttribute('aria-expanded', String(!zu)); ls.set('blickZu', zu); }
$('#blick-kopf').onclick = () => klappeBlick(!$('#blick').classList.contains('zu'));
klappeBlick(ls.get('blickZu', false));
addEventListener('keydown', e => {
  if (e.target.matches('input, textarea, select')) return;
  const w = { 1: 'drehen', 2: 'punkt', 3: 'linie', 4: 'mass' }[e.key];
  if (w) { const t = e.timeStamp; setTimeout(() => { if (MS.t <= t) { setzeWerkzeug(w); schliesseKreis(); } }, MS_GAP + 10); }   // tippt der Messschieber weiter, war es kein Kürzel
  if (e.key === 'f') einpassen();
  if (e.key === 'z') { S.modus = S.modus === 'zebra' ? 'ton' : 'zebra'; setzeSeg('#modus', S.modus); wendeAn(); }
  if (e.key === 'Escape' && !$('#kreis').hidden) { schliesseKreis(); return; }
  if (e.key === 'Escape') { if (S.massStart) { S.marken.pop(); S.massStart = null; zeigeMarken(); } setzeWerkzeug('drehen'); neuZeichnen = true; }
});

// Live: Server-Ereignisse
function verbinde() {
  const es = new EventSource('/api/events');
  es.onmessage = async e => {
    const ev = JSON.parse(e.data);
    if (ev.typ === 'druck') { holeDruck(true); return; }
    if (ev.projekt !== S.projekt) return;
    if (ev.typ === 'messen') {
      const vorher = new Set((S.info.messen || []).filter(b => !b.eingetragen).map(b => b.id));
      await ladeInfo();
      if ((S.info.messen || []).some(b => !b.eingetragen && !vorher.has(b.id))) { zeigeReiter('messen'); status('Die Session braucht Maße', true); }
      return;
    }
    if (ev.typ === 'blatt' || ev.typ === 'ansicht') { await ladeInfo(); if (ev.typ === 'ansicht') status('Die Session hat eine Ansicht geschickt', true); return; }
    const vorher = new Set(S.info.versionen.map(v => v.name));
    await ladeInfo();
    const ordner = ev.pfad.split('/').slice(0, -1).join('/');
    const betroffen = S.info.versionen.find(v => v.pfad === ordner)?.name;
    if (betroffen && !vorher.has(betroffen) && $('#folgen').checked) { await waehleA(betroffen); status(`neu: ${betroffen}`, true); return; }
    zeigeVersionen();
    if (betroffen === S.A) { await ladeSeite('A'); status(T('{0} neu gebaut {1}', S.A, new Date().toLocaleTimeString(LOKAL)), true); }
    else if (betroffen === S.B) await ladeSeite('B');
    else if (betroffen && $('#folgen').checked && betroffen === neueste()) { await waehleA(betroffen); status(T('{0} neu gebaut', betroffen), true); }
  };
  es.onerror = () => status('Server getrennt, verbinde neu …', false, true);
}

// ---------------------------------------------------------------- Farbe und Oberfläche
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
// ---------------------------------------------------------------- Filament-Bibliothek
$('#bib-knopf').onclick = () => ($('#bib').hidden ? oeffneBib() : schliesseBib());
// Zwei Quellen: S.filamente = eigene Liste (filamente.json: Bestand, gemerkt, selbst angelegt, mit Quelle),
// S.bib = SpoolmanDB (bibliothek/spoolmandb.json, nur lesen, Farbcodes aus der Community).
// Gleiche id: der eigene Eintrag überdeckt den aus der Bibliothek. Das Menü am Teil greift nur darauf zu.
const BIB = { index: new Map(), stand: '', ziel: null, sicht: 'alle', grenze: 120, offen: null, bearbeite: null };
const SYN = { gelb: 'yellow', rot: 'red', blau: 'blue', grün: 'green', gruen: 'green', schwarz: 'black', weiß: 'white', weiss: 'white',
  grau: 'grey|gray', lila: 'purple|violet|lilac', violett: 'violet|purple', rosa: 'pink', pink: 'pink', braun: 'brown', silber: 'silver',
  türkis: 'teal|turquoise|cyan', tuerkis: 'teal|turquoise|cyan', durchsichtig: 'clear|transparent|translucent', klar: 'clear',
  seide: 'silk', matt: 'matte|matt', holz: 'wood', marmor: 'marble', leuchtend: 'glow', haut: 'skin', beige: 'beige|sand',
  oliv: 'olive', creme: 'cream|ivory', elfenbein: 'ivory', kupfer: 'copper', bronze: 'bronze', natur: 'natural' };
function filament(id) { return S.filamente.find(x => x.id === id) || BIB.index.get(id); }
function eigenes(id) { return S.filamente.find(x => x.id === id); }
function alleFilamente() { const e = new Set(S.filamente.flatMap(f => [f.id, f.basis])); return [...S.filamente, ...S.bib.filter(f => !e.has(f.id))]; }
function quelleVon(f) { return f.quelle || (f.id.startsWith('sdb:') ? 'SpoolmanDB' : ''); }
// Verfügbarkeit in Deutschland je Hersteller (bibliothek/verfuegbarkeit.json); Bestand = liegt da
const VERF = new Map();
const STUFE = { da: ['da', 'liegt im Bestand'], de: ['DE', 'im deutschen Handel'], eu: ['EU', 'Versand aus einem EU-Shop'], fern: ['Übersee', 'nur aus Übersee'] };
function verf(f) { return eigenes(f.id)?.bestand ? { stufe: 'da' } : VERF.get((f.hersteller || '').toLowerCase()) || null; }
function verfOk(f, grenze) {
  if (grenze === 'alle') return true;
  const s = verf(f)?.stufe;
  return s === 'da' || s === 'de' || (grenze === 'eu' && s === 'eu');
}
// Farbabstand CIEDE2000 (ΔE ≈ 1 kaum sichtbar, ≈ 3 nebeneinander erkennbar, > 6 deutlich anders)
function lab(hex) {
  const n = parseInt(hex.slice(1), 16);
  const c = [n >> 16 & 255, n >> 8 & 255, n & 255].map(v => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  const x = (c[0] * 0.4124 + c[1] * 0.3576 + c[2] * 0.1805) / 0.95047, y = c[0] * 0.2126 + c[1] * 0.7152 + c[2] * 0.0722, z = (c[0] * 0.0193 + c[1] * 0.1192 + c[2] * 0.9505) / 1.08883;
  const f = v => v > 216 / 24389 ? Math.cbrt(v) : (24389 / 27 * v + 16) / 116;
  return [116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))];
}
function de2000([L1, a1, b1], [L2, a2, b2]) {
  const rad = Math.PI / 180, p7 = v => v ** 7;
  const Cm = (Math.hypot(a1, b1) + Math.hypot(a2, b2)) / 2, G = 0.5 * (1 - Math.sqrt(p7(Cm) / (p7(Cm) + p7(25))));
  const a1p = a1 * (1 + G), a2p = a2 * (1 + G), C1 = Math.hypot(a1p, b1), C2 = Math.hypot(a2p, b2);
  const hw = (x, y) => { if (!x && !y) return 0; const w = Math.atan2(y, x) / rad; return w < 0 ? w + 360 : w; };
  const h1 = hw(a1p, b1), h2 = hw(a2p, b2);
  let dh = C1 * C2 === 0 ? 0 : h2 - h1; if (dh > 180) dh -= 360; else if (dh < -180) dh += 360;
  const dL = L2 - L1, dC = C2 - C1, dH = 2 * Math.sqrt(C1 * C2) * Math.sin(dh / 2 * rad);
  const Lm = (L1 + L2) / 2, Cp = (C1 + C2) / 2;
  let hm = h1 + h2; if (C1 * C2 !== 0) { if (Math.abs(h1 - h2) > 180) hm += hm < 360 ? 360 : -360; hm /= 2; }
  const T = 1 - 0.17 * Math.cos((hm - 30) * rad) + 0.24 * Math.cos(2 * hm * rad) + 0.32 * Math.cos((3 * hm + 6) * rad) - 0.2 * Math.cos((4 * hm - 63) * rad);
  const dT = 30 * Math.exp(-(((hm - 275) / 25) ** 2)), Rc = 2 * Math.sqrt(p7(Cp) / (p7(Cp) + p7(25)));
  const Sl = 1 + 0.015 * (Lm - 50) ** 2 / Math.sqrt(20 + (Lm - 50) ** 2), Sc = 1 + 0.045 * Cp, Sh = 1 + 0.015 * Cp * T, Rt = -Math.sin(2 * dT * rad) * Rc;
  return Math.sqrt((dL / Sl) ** 2 + (dC / Sc) ** 2 + (dH / Sh) ** 2 + Rt * (dC / Sc) * (dH / Sh));
}
function abstand(f, ziel) { if (f.farbe2 || f.farben) return Infinity; f._lab ??= lab(f.farbe); return de2000(ziel, f._lab); }
function passende(hex, { grenze = 'de', n = 6, liste = alleFilamente() } = {}) {
  const z = lab(hex);
  return liste.filter(f => verfOk(f, grenze)).map(f => [f, abstand(f, z)]).filter(x => x[1] < Infinity).sort((a, b) => a[1] - b[1]).slice(0, n);
}
// Filament-Set und Farbe je Teil gehören dem Projekt: projekte/<p>/cockpit/filamente.json (dazu Kopie im Browser)
const imSet = f => S.set.includes(f.id);
const projektZeit = {};
function speichereProjekt() {
  const p = S.projekt, body = JSON.stringify({ set: S.set, teile: S.farben });
  clearTimeout(projektZeit[p]);
  projektZeit[p] = setTimeout(() => fetch(`/api/projektfarben/${encodeURIComponent(p)}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body })
    .then(r => { if (!r.ok) throw new Error(r.status); }).catch(() => status('Farben nicht im Projekt gespeichert', false, true)), 400);
}
async function ladeProjektFarben(name) {
  let d = null; try { d = await (await fetch(`/api/projektfarben/${encodeURIComponent(name)}`)).json(); } catch {}
  const lokal = ls.get(`farben:${name}`, {});
  S.set = Array.isArray(d?.set) ? d.set : [];
  if (d?.teile && Object.keys(d.teile).length) S.farben = d.teile;
  else { S.farben = lokal; if (Object.keys(lokal).length) speichereProjekt(); }   // einmalige Übernahme aus dem Browser
}
function umschaltenSet(f) {
  S.set = imSet(f) ? S.set.filter(x => x !== f.id) : [...S.set, f.id];
  speichereProjekt(); zeigeBibliothek();
}
function farbVerlauf(f) {
  const c = f.farben || (f.farbe2 ? [f.farbe, f.farbe2] : null);
  return c ? `linear-gradient(135deg, ${c.map((x, i) => `${x} ${i / c.length * 100}% ${(i + 1) / c.length * 100}%`).join(', ')})` : f.farbe;
}
function suchText(f) { return (f._s ??= `${f.hersteller} ${f.name} ${f.material} ${S.oberflaechen[f.oberflaeche]?.label || ''}`.toLowerCase().replace(/[™®]/g, '')); }
function passt(f, q) {
  if (!q) return true;
  const t = suchText(f);
  return q.toLowerCase().split(/\s+/).filter(Boolean).every(w => (w + (SYN[w] ? '|' + SYN[w] : '')).split('|').some(a => t.includes(a)));
}
function rang(f) {
  // Set, Bestand, Gemerkt, Eigene, dann nach Verfügbarkeit in DE
  const e = eigenes(f.id); if (imSet(f)) return 0; if (e?.bestand) return 1; if (e?.gemerkt) return 2; if (e) return 3;
  return { de: 4, eu: 5, fern: 7 }[verf(f)?.stufe] ?? 6;
}
async function speichereFilamente() {
  try {
    const r = await fetch('/api/filamente', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ filamente: S.filamente.map(({ _s, ...f }) => f) }) });
    if (!r.ok) throw new Error((await r.json()).fehler);
  } catch (e) { status(T('Filamente nicht gespeichert: {0}', e.message), false, true); }
}
function umschalten(f, feld) {
  // Bestand/Gemerkt; ein Eintrag aus der Bibliothek wird dafür in die eigene Liste übernommen
  let e = eigenes(f.id);
  if (!e) { const { _s, ...k } = f; e = { ...k, quelle: quelleVon(f) }; S.filamente.push(e); }
  e[feld] = !e[feld];
  if (!e.bestand && !e.gemerkt && !e.eigen) S.filamente = S.filamente.filter(x => x !== e);
  speichereFilamente(); zeigeBibliothek(); zeigeTeile();
}
function setzeFarbe(datei, w) {
  if (w) S.farben[datei] = w; else delete S.farben[datei];
  if (w && S.modus !== 'farbe') { S.modus = 'farbe'; ls.set('modus', 'farbe'); setzeSeg('#modus', 'farbe'); }
  merkeFarben(); wendeAn(); zeigeTeile();
}
function filZeile(f, an) {
  // eine Zeile: Farbfeld, Name, Hersteller · Material, Oberfläche
  const b = document.createElement('button'); b.type = 'button'; b.className = 'fil' + (an ? ' an' : '');
  b.innerHTML = `<span class="farbe"></span><span class="n"><span></span><small></small></span>`;
  b.firstChild.style.background = farbVerlauf(f);
  b.children[1].firstChild.textContent = f.name + (f.unverifiziert ? ' ~' : '');
  b.children[1].lastChild.textContent = [f.hersteller, f.material, S.oberflaechen[f.oberflaeche]?.label || f.oberflaeche].filter(Boolean).join(' · ');
  const v = verf(f);
  if (v) b.children[1].lastChild.append(' ', Object.assign(document.createElement('b'), { className: `vf vf-${v.stufe}`, textContent: STUFE[v.stufe]?.[0] || '', title: T(STUFE[v.stufe]?.[1] || '') + (v.wo ? `: ${v.wo}` : '') }));
  b.title = [f.hersteller, f.name, f.material, f.notiz, T(f.unverifiziert ? 'Farbe geschätzt' : quelleVon(f) === 'SpoolmanDB' ? 'Farbe aus SpoolmanDB (Community)' : 'Farbe laut Quelle')].filter(Boolean).join(' · ');
  return b;
}

function merkeFarben() { ls.set(`farben:${S.projekt}`, S.farben); speichereProjekt(); }
function farbWahl(datei, anker) {
  // Menü am Farbfeld eines Teils: Zugriff auf die Bibliothek (schon benutzt, Bestand, gemerkt, Suche), freie Farbe
  document.querySelector('#farbwahl')?.remove();
  const d = document.createElement('div'); d.id = 'farbwahl'; d.className = 'nc-panel';
  const akt = S.farben[datei] || {};
  const kopf = t => Object.assign(document.createElement('h3'), { textContent: t });
  const such = Object.assign(document.createElement('input'), { type: 'search', className: 'nc-input such', placeholder: T('Suchen ({0})', alleFilamente().length) });
  const inhalt = document.createElement('div');
  const zeileOben = document.createElement('div'); zeileOben.className = 'oben';
  const zurBib = Object.assign(document.createElement('button'), { type: 'button', className: 'nc-btn nc-btn--sm', textContent: 'Bibliothek', title: 'Alle Filamente: suchen, filtern, Bestand pflegen, eigene anlegen' });
  zurBib.onclick = () => zurBibliothek(such.value.trim());
  zeileOben.append(such, zurBib);
  d.append(zeileOben, inhalt);
  const zeile = f => { const b = filZeile(f, akt.f === f.id); b.onclick = () => setze({ f: f.id }); return b; };
  function fuelle() {
    inhalt.replaceChildren();
    const q = such.value.trim();
    if (q) {
      const t = alleFilamente().filter(f => passt(f, q)).sort((a, b) => rang(a) - rang(b));
      inhalt.append(kopf(T('{0} Treffer', t.length)), ...t.slice(0, 40).map(zeile));
      if (t.length > 40) { const m = Object.assign(document.createElement('button'), { type: 'button', className: 'nc-btn nc-btn--quiet nc-btn--sm', textContent: T('alle {0} in der Bibliothek', t.length) }); m.onclick = () => zurBibliothek(q); inhalt.append(m); }
      return;
    }
    const set = S.set.map(filament).filter(Boolean);
    if (set.length) inhalt.append(kopf(T('Set {0}', S.projekt)), ...set.map(zeile));
    const benutzt = new Map();
    for (const [t, w] of Object.entries(S.farben)) if (t !== datei && w && !(w.f && S.set.includes(w.f))) benutzt.set(w.f ? 'f:' + w.f : `x:${w.farbe}:${w.ob}`, w);
    if (benutzt.size) {
      inhalt.append(kopf('Schon benutzt'));
      for (const w of benutzt.values()) {
        const f = w.f && filament(w.f);
        if (f) { inhalt.append(zeile(f)); continue; }
        if (!w.farbe) continue;
        const b = filZeile({ id: 'frei', name: w.farbe.toUpperCase(), hersteller: 'freie Farbe', farbe: w.farbe, oberflaeche: w.ob }, akt.farbe === w.farbe && akt.ob === w.ob);
        b.onclick = () => setze({ farbe: w.farbe, ob: w.ob });
        inhalt.append(b);
      }
    }
    const best = S.filamente.filter(f => f.bestand && !imSet(f)), gem = S.filamente.filter(f => f.gemerkt && !f.bestand && !imSet(f));
    if (best.length) inhalt.append(kopf('Im Bestand'), ...best.map(zeile));
    if (gem.length) inhalt.append(kopf('Gemerkt'), ...gem.map(zeile));
  }
  such.oninput = fuelle;
  such.onkeydown = e => { if (e.key === 'Enter') inhalt.querySelector('.fil')?.click(); };
  fuelle();
  d.append(kopf('Frei'));
  const frei = document.createElement('div'); frei.className = 'frei';
  frei.innerHTML = `<input type="color" aria-label="Freie Farbe"><select class="nc-input" aria-label="Oberfläche"></select><button type="button" class="nc-btn nc-btn--sm">setzen</button>`;
  const [ci, si, ok] = frei.children;
  ci.value = akt.farbe || wahlFuer(datei)?.farbe || '#d8d0c4';
  si.innerHTML = Object.entries(S.oberflaechen).map(([k, o]) => `<option value="${k}">${o.label}</option>`).join('');
  si.value = akt.ob || wahlFuer(datei)?.ob || 'glanz';
  const passt_ = document.createElement('div'); passt_.className = 'passend';
  function vorschlag() {
    // passende Filamente zur freien Farbe, im deutschen Handel oder im Bestand
    // gleiche Materialfamilie wie das bisherige Filament des Teils, sonst PLA
    const fam = x => (x || '').toUpperCase().split(/[-+ ]/)[0];
    const fm = fam(akt.f && filament(akt.f)?.material) || 'PLA';
    passt_.replaceChildren(kopf(T('Passend · {0} · in DE erhältlich', fm)));
    for (const [f, de] of passende(ci.value, { n: 5, liste: alleFilamente().filter(x => fam(x.material) === fm) })) {
      const b = filZeile(f, false); b.onclick = () => setze({ f: f.id });
      b.append(Object.assign(document.createElement('span'), { className: 'de', textContent: `ΔE ${de.toFixed(1)}`, title: 'Farbabstand CIEDE2000: unter 2 kaum zu sehen, über 5 deutlich' }));
      passt_.append(b);
    }
    const m = Object.assign(document.createElement('button'), { type: 'button', className: 'nc-btn nc-btn--quiet nc-btn--sm', textContent: 'mehr in der Bibliothek' });
    m.onclick = () => zurBibliothek('', ci.value); passt_.append(m);
  }
  ci.oninput = () => { setze({ farbe: ci.value, ob: si.value }, true); vorschlag(); };
  si.onchange = () => setze({ farbe: ci.value, ob: si.value }, true);
  ok.onclick = () => setze({ farbe: ci.value, ob: si.value });
  d.append(frei, passt_);
  if (akt.farbe) vorschlag();
  const unten = document.createElement('div'); unten.className = 'unten';
  unten.innerHTML = `<button type="button" class="nc-btn nc-btn--quiet nc-btn--sm">Ton (keine Farbe)</button><button type="button" class="nc-btn nc-btn--quiet nc-btn--sm">auf alle sichtbaren</button>`;
  unten.children[0].onclick = () => { setzeFarbe(datei, null); d.remove(); };
  unten.children[1].onclick = () => { const w = S.farben[datei]; if (w) for (const t of S.teile) S.farben[t] = { ...w }; setzeFarbe(datei, w); d.remove(); };
  d.append(unten);
  function zurBibliothek(q, farbe) { d.remove(); oeffneBib({ ziel: datei, q, farbe }); }
  function setze(w, offen) { setzeFarbe(datei, w); if (!offen) d.remove(); }
  document.body.appendChild(d);
  const r = anker.getBoundingClientRect();
  d.style.left = `${Math.min(r.right + 8, innerWidth - d.offsetWidth - 8)}px`; d.style.top = `${Math.max(8, Math.min(r.top - 8, innerHeight - d.offsetHeight - 8))}px`;
  such.focus();
  setTimeout(() => addEventListener('pointerdown', function zu(e) { if (!d.contains(e.target)) { d.remove(); removeEventListener('pointerdown', zu, true); } }, true));
}

function oeffneBib({ ziel = null, q = '', farbe = null } = {}) {
  const k = $('#bib'); k.hidden = false; $('#bib-knopf').classList.add('an');
  BIB.ziel = ziel; zeigeBibliothek();
  $('#bib-such').value = q;
  if (farbe) { $('#bib-farbe').value = farbe; $('#bib-nachfarbe').checked = true; }
  BIB.grenze = 120; zeigeBibliothek();
  (farbe ? $('#bib-farbe') : $('#bib-such')).focus();
}
function schliesseBib() { $('#bib').hidden = true; $('#bib-knopf').classList.remove('an'); BIB.ziel = null; }
function zeigeBibliothek() {
  // Schublade „Filamente“: suchen, nach Farbe finden, filtern; Set des Projekts, Bestand, Gemerktes, eigene Filamente
  const p = $('#bib');
  if (!p.dataset.gebaut) {
    p.dataset.gebaut = 1;
    p.innerHTML = `
      <div class="bib-titel"><h2>Filamente</h2><button type="button" class="nc-btn nc-btn--quiet nc-btn--sm nc-btn--icon" id="bib-zu" aria-label="Schließen" title="Schließen (Esc)"><i class="ic" style="--i:url(/nc/icons/close.svg)"></i></button></div>
      <input id="bib-such" type="search" class="nc-input" placeholder="Suchen: Hersteller, Name, Farbe (auch deutsch) …">
      <div class="bib-farbe"><label class="chk"><input id="bib-nachfarbe" type="checkbox"> nach Farbe</label><input id="bib-farbe" type="color" value="#5f778e" aria-label="Wunschfarbe">
        <select id="bib-v" class="nc-input" aria-label="Verfügbarkeit"><option value="alle">überall</option><option value="de" selected>in DE erhältlich</option><option value="eu">DE und EU-Versand</option></select></div>
      <div class="nc-seg voll" id="bib-sicht" role="tablist"><button type="button" data-v="alle" class="an">Alle</button><button type="button" data-v="set">Set</button><button type="button" data-v="bestand">Bestand</button><button type="button" data-v="gemerkt">Gemerkt</button><button type="button" data-v="eigen">Eigene</button></div>
      <div class="bib-filter"><select id="bib-h" class="nc-input" aria-label="Hersteller"></select><select id="bib-m" class="nc-input" aria-label="Material"></select><select id="bib-o" class="nc-input" aria-label="Oberfläche"></select></div>
      <div id="bib-ziel" class="bib-ziel" hidden><span></span><button type="button" class="nc-btn nc-btn--quiet nc-btn--sm nc-btn--icon" aria-label="Ziel lösen" title="Ziel lösen"><i class="ic" style="--i:url(/nc/icons/close.svg)"></i></button></div>
      <form id="bib-form" class="bib-form" hidden autocomplete="off"></form>
      <div class="bib-kopf"><h3 id="bib-zahl"></h3><button id="bib-neu" type="button" class="nc-btn nc-btn--quiet nc-btn--sm">Eigenes anlegen</button></div>
      <div id="bib-liste"></div>
      <p class="hinweis" id="bib-quelle"></p>`;
    const neu = () => { BIB.grenze = 120; zeigeBibliothek(); };
    $('#bib-such').oninput = neu;
    $('#bib-farbe').oninput = () => { $('#bib-nachfarbe').checked = true; neu(); };
    for (const id of ['#bib-h', '#bib-m', '#bib-o', '#bib-v', '#bib-nachfarbe']) $(id).onchange = neu;
    seg('#bib-sicht', v => { BIB.sicht = v; neu(); });
    $('#bib-ziel button').onclick = () => { BIB.ziel = null; zeigeBibliothek(); };
    $('#bib-neu').onclick = () => formular(null);
    $('#bib-zu').onclick = schliesseBib;
    p.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('#bib-form').contains(e.target)) { e.stopPropagation(); schliesseBib(); } });
  }
  const alle = alleFilamente();
  const opt = (sel, leer, werte) => { const s = $(sel), v = s.value; s.innerHTML = `<option value="">${leer}</option>` + werte.map(([k, l]) => `<option value="${esc(k)}">${esc(l)}</option>`).join(''); s.value = werte.some(([k]) => k === v) ? v : ''; };
  const zaehle = key => { const c = new Map(); for (const f of alle) c.set(f[key], (c.get(f[key]) || 0) + 1); return c; };
  const hc = zaehle('hersteller'), mc = zaehle('material');
  opt('#bib-h', 'alle Hersteller', [...hc].sort((a, b) => a[0].localeCompare(b[0], 'de')).map(([k, n]) => [k, `${k} (${n})${VERF.get(k.toLowerCase()) ? ' · ' + T(STUFE[VERF.get(k.toLowerCase()).stufe][0]) : ''}`]));
  opt('#bib-m', 'alle Materialien', [...mc].sort((a, b) => b[1] - a[1]).map(([k, n]) => [k, `${k} (${n})`]));
  opt('#bib-o', 'alle Oberflächen', Object.entries(S.oberflaechen).map(([k, o]) => [k, o.label]));
  const q = $('#bib-such').value.trim(), h = $('#bib-h').value, m = $('#bib-m').value, o = $('#bib-o').value, vg = $('#bib-v').value;
  const nachFarbe = $('#bib-nachfarbe').checked, ziel = nachFarbe && lab($('#bib-farbe').value);
  const sicht = { alle: () => true, set: imSet, bestand: f => eigenes(f.id)?.bestand, gemerkt: f => eigenes(f.id)?.gemerkt, eigen: f => eigenes(f.id)?.eigen }[BIB.sicht];
  let t = alle.filter(f => sicht(f) && (!h || f.hersteller === h) && (!m || f.material === m) && (!o || f.oberflaeche === o) && verfOk(f, vg) && passt(f, q));
  const dE = new Map();
  if (nachFarbe) { for (const f of t) dE.set(f, abstand(f, ziel)); t = t.filter(f => dE.get(f) < Infinity).sort((a, b) => dE.get(a) - dE.get(b)); }
  else t.sort((a, b) => rang(a) - rang(b));
  const zl = $('#bib-ziel'); zl.hidden = !BIB.ziel;
  if (BIB.ziel) zl.firstChild.innerHTML = `Klick setzt die Farbe von <b></b>`, zl.querySelector('b').textContent = BIB.ziel.replace(/\.stl$/i, '');
  const akt = BIB.ziel && S.farben[BIB.ziel]?.f;
  const liste = $('#bib-liste'); liste.replaceChildren();
  $('#bib-zahl').textContent = T('{0} von {1}', t.length, alle.length) + (nachFarbe ? T(' · nach Farbabstand') : '');
  for (const f of t.slice(0, BIB.grenze)) {
    const e = eigenes(f.id);
    const z = document.createElement('div'); z.className = 'bib-z' + (BIB.offen === f.id ? ' offen' : '');
    const b = filZeile(f, akt === f.id);
    if (nachFarbe) b.append(Object.assign(document.createElement('span'), { className: 'de', textContent: `ΔE ${dE.get(f).toFixed(1)}`, title: 'Farbabstand CIEDE2000: unter 2 kaum zu sehen, über 5 deutlich' }));
    b.onclick = () => {
      if (BIB.ziel) { setzeFarbe(BIB.ziel, { f: f.id }); status(`${BIB.ziel.replace(/\.stl$/i, '')}: ${f.name}`, true); zeigeBibliothek(); return; }
      BIB.offen = BIB.offen === f.id ? null : f.id; zeigeBibliothek();
    };
    const knopf = (an, txt, titel, fn) => { const k = Object.assign(document.createElement('button'), { type: 'button', className: 'mk' + (an ? ' an' : ''), textContent: txt, title: titel }); k.onclick = fn; return k; };
    z.append(b, knopf(imSet(f), 'Set', T('Im Filament-Set von {0}', S.projekt), () => umschaltenSet(f)),
      knopf(e?.bestand, 'Bestand', 'Liegt da', () => umschalten(f, 'bestand')), knopf(e?.gemerkt, 'Merken', 'Merken', () => umschalten(f, 'gemerkt')));
    if (BIB.offen === f.id) z.append(detail(f, e));
    liste.append(z);
  }
  if (t.length > BIB.grenze) { const mehr = Object.assign(document.createElement('button'), { type: 'button', className: 'nc-btn nc-btn--quiet nc-btn--sm', textContent: T('weitere {0} zeigen', Math.min(t.length - BIB.grenze, 300)) }); mehr.onclick = () => { BIB.grenze += 300; zeigeBibliothek(); }; liste.append(mehr); }
  $('#bib-quelle').textContent = T('Bibliothek: SpoolmanDB (MIT), Stand {0}, {1} Filamente von {2} Herstellern; Farbcodes aus der Community, nicht geprüft; ~ = geschätzt. ', BIB.stand || '–', S.bib.length, new Set(S.bib.map(f => f.hersteller)).size)
    + T('Verfügbarkeit je Hersteller, nicht je Farbe (Stand {0}): DE = deutscher Handel, EU = Versand aus EU-Shop; für 3DJake geprüft, sonst eingeschätzt. ', VERF.stand || '–')
    + T('Set und Farben je Teil: projekte/{0}/cockpit/filamente.json; Bestand, Gemerktes, Eigenes: werkzeuge/cockpit/filamente.json.', S.projekt);
}
function detail(f, e) {
  const d = document.createElement('div'); d.className = 'bib-detail';
  const v = VERF.get((f.hersteller || '').toLowerCase());
  const werte = [['Düse', f.duese && `${f.duese} °C`], ['Bett', f.bett && `${f.bett} °C`], ['Dichte', f.dichte && `${f.dichte} g/cm³`], ['Farbe', [f.farbe, f.farbe2].filter(Boolean).join(' / ')], ['Quelle', quelleVon(f)], ['Notiz', f.notiz],
    ['Handel', v ? `${T(STUFE[v.stufe][1])}: ${v.wo}${v.geprueft ? '' : T(' (eingeschätzt)')}` : 'unbekannt']].filter(x => x[1]);
  d.innerHTML = `<dl>${werte.map(([k]) => `<dt>${k}</dt><dd></dd>`).join('')}</dl><div class="knoepfe"></div>`;
  d.querySelectorAll('dd').forEach((dd, i) => {
    const v = String(werte[i][1]);
    if (/^https?:/.test(v)) dd.append(Object.assign(document.createElement('a'), { href: v, target: '_blank', rel: 'noopener', textContent: new URL(v).hostname }));
    else dd.textContent = v;
  });
  const kn = d.lastChild;
  const wort = encodeURIComponent(`${f.hersteller} ${f.name.replace(/[™®]/g, '')}`);
  const such = document.createElement('div'); such.className = 'such-links';
  for (const [n, u] of [['bei 3DJake suchen', `https://www.3djake.de/search?keyword=${wort}`], ['bei Amazon.de suchen', `https://www.amazon.de/s?k=${wort}+filament`]])
    such.append(Object.assign(document.createElement('a'), { href: u, target: '_blank', rel: 'noopener', textContent: n }));
  d.insertBefore(such, kn);
  const k = (txt, fn, quiet) => { const b = Object.assign(document.createElement('button'), { type: 'button', className: 'nc-btn nc-btn--sm' + (quiet ? ' nc-btn--quiet' : ''), textContent: txt }); b.onclick = fn; kn.append(b); };
  if (e?.eigen) {
    k('bearbeiten', () => formular(e));
    k('löschen', ev => {
      // zweistufig: erst fragen, dann löschen (kein Browser-Dialog)
      const b = ev.currentTarget;
      if (!b.dataset.sicher) { b.dataset.sicher = 1; b.textContent = 'wirklich löschen?'; b.classList.remove('nc-btn--quiet'); return; }
      S.filamente = S.filamente.filter(x => x !== e); BIB.offen = null; speichereFilamente(); zeigeBibliothek(); zeigeTeile();
    }, true);
  } else k('als eigenes ändern', () => formular({ ...f, id: null, quelle: quelleVon(f) }));
  return d;
}
function formular(e) {
  // eigenes Filament anlegen oder ändern (Farbe, zweite Farbe, Oberfläche, Quelle, Bestand)
  const fm = $('#bib-form'); fm.hidden = false; BIB.bearbeite = e?.id || null;
  const hs = [...new Set(alleFilamente().map(f => f.hersteller))].sort((a, b) => a.localeCompare(b, 'de'));
  const ms = [...new Set(alleFilamente().map(f => f.material))].sort();
  fm.innerHTML = `
    <h3>${T(e?.id ? 'Filament ändern' : 'Eigenes Filament')}</h3>
    <label>Hersteller<input name="hersteller" class="nc-input" list="bib-hl" required></label>
    <label>Name<input name="name" class="nc-input" required></label>
    <div class="reihe"><label>Material<input name="material" class="nc-input" list="bib-ml" value="PLA"></label>
      <label>Oberfläche<select name="oberflaeche" class="nc-input">${Object.entries(S.oberflaechen).map(([k, o]) => `<option value="${k}">${o.label}</option>`).join('')}</select></label></div>
    <div class="reihe farben"><label>Farbe<input name="farbe" type="color" value="#d8d0c4"></label>
      <label><span><input name="zwei" type="checkbox"> zweite</span><input name="farbe2" type="color" value="#808080"></label>
      <label class="chk"><input name="unverifiziert" type="checkbox"> geschätzt</label></div>
    <label>Quelle (Link oder Text)<input name="quelle" class="nc-input"></label>
    <label>Notiz<input name="notiz" class="nc-input"></label>
    <div class="reihe"><label class="chk"><input name="bestand" type="checkbox"> im Bestand</label><label class="chk"><input name="gemerkt" type="checkbox"> merken</label></div>
    <div class="knoepfe"><button type="submit" class="nc-btn nc-btn--sm">Speichern</button><button type="button" class="nc-btn nc-btn--quiet nc-btn--sm" data-a="ab">Abbrechen</button></div>
    <datalist id="bib-hl">${hs.map(h => `<option value="${esc(h)}">`).join('')}</datalist>
    <datalist id="bib-ml">${ms.map(h => `<option value="${esc(h)}">`).join('')}</datalist>`;
  const el = fm.elements;
  if (e) {
    for (const n of ['hersteller', 'name', 'material', 'oberflaeche', 'farbe', 'quelle', 'notiz']) if (e[n]) el[n].value = e[n];
    if (e.farbe2) { el.zwei.checked = true; el.farbe2.value = e.farbe2; }
    el.unverifiziert.checked = !!e.unverifiziert; el.bestand.checked = !!e.bestand; el.gemerkt.checked = !!e.gemerkt;
  } else el.bestand.checked = true;
  fm.querySelector('[data-a=ab]').onclick = () => { fm.hidden = true; };
  fm.onsubmit = ev => {
    ev.preventDefault();
    const n = {
      hersteller: el.hersteller.value.trim(), name: el.name.value.trim(), material: el.material.value.trim() || 'PLA',
      oberflaeche: el.oberflaeche.value, farbe: el.farbe.value.toUpperCase(), eigen: true,
      bestand: el.bestand.checked, gemerkt: el.gemerkt.checked, unverifiziert: el.unverifiziert.checked,
      quelle: el.quelle.value.trim(), notiz: el.notiz.value.trim(),
    };
    if (el.zwei.checked) n.farbe2 = el.farbe2.value.toUpperCase();
    for (const k of ['quelle', 'notiz']) if (!n[k]) delete n[k];
    const alt = BIB.bearbeite && eigenes(BIB.bearbeite);
    if (alt) { for (const k of Object.keys(alt)) if (k !== 'id') delete alt[k]; Object.assign(alt, n); }
    else {
      const basis = 'eigen:' + `${n.hersteller}-${n.name}`.toLowerCase().normalize('NFD').replace(/[^\w]+/g, '-').replace(/^-|-$/g, '').slice(0, 60);
      let id = basis, i = 2; while (filament(id)) id = `${basis}-${i++}`;
      S.filamente.push({ id, ...n }); BIB.offen = id;
    }
    fm.hidden = true; speichereFilamente(); zeigeBibliothek(); zeigeTeile(); wendeAn();
  };
  fm.scrollIntoView({ block: 'nearest' }); (e ? el.name : el.hersteller).focus();
}

// ---------------------------------------------------------------- Druck: Zeit und Filament der sichtbaren Teile
// Faustregel sofort aus der Geometrie, dann echte Werte: der Server schneidet jedes Teil einzeln im Hintergrund
// (Generic PLA kühl, 0,20 Standard, 15 %, ohne Stützen, Lage wie im STL) und merkt sie sich je Änderungszeit.
function dauer(sek) { if (sek == null) return '–'; const h = Math.floor(sek / 3600), m = Math.round(sek % 3600 / 60); return h ? `${h} h ${String(m).padStart(2, '0')}` : `${m} min`; }
function kenngroessen(g) {
  if (g.userData.kg) return g.userData.kg;
  const p = g.attributes.position.array; let v = 0, a = 0;
  const A = new THREE.Vector3(), B = new THREE.Vector3(), C = new THREE.Vector3(), X = new THREE.Vector3();
  for (let i = 0; i < p.length; i += 9) {
    A.fromArray(p, i); B.fromArray(p, i + 3); C.fromArray(p, i + 6);
    v += A.dot(X.copy(B).cross(C)) / 6;
    a += X.copy(B).sub(A).cross(C.clone().sub(A)).length() / 2;
  }
  return (g.userData.kg = { vol: Math.abs(v), flaeche: a });
}
function faustregel(g) {
  // Hülle: 3 Wände bzw. 4–5 Deckschichten ≈ 1,2 mm über die ganze Oberfläche, innen 15 % Füllung, PLA 1,24 g/cm³.
  // Geeicht am 26.11. an zehn geschnittenen Teilen (4–1117 g): Gramm × 0,85;
  // Zeit ≈ 25 min Anlauf (Aufheizen, Leveln, Spülen) + 115 s je Gramm. Abweichung meist unter 20 %.
  const { vol, flaeche } = kenngroessen(g);
  const huelle = Math.min(vol, flaeche * 1.2), material = huelle + (vol - huelle) * 0.15;
  const gramm = material * 1.24 / 1000 * 0.85;
  return { g: gramm, sek: 1500 + gramm * 115, vol };
}
function sichtbareTeile() {
  const grp = gA.children.length ? gA : gB;
  return grp.children.filter(m => S.teile.has(m.userData.datei));
}
// Nicht gedruckt: Attrappen (Fremdteile zur Anschauung) und Silikon (gegossen)
const NICHT_GEDRUCKT = /attrappe|silikon/i;
function druckSumme() {
  const s = { n: 0, g: 0, sek: 0, fertig: true };
  for (const m of sichtbareTeile().filter(m => !NICHT_GEDRUCKT.test(m.userData.datei))) {
    const d = S.druck[m.userData.pfad], f = faustregel(m.geometry);
    const ok = d?.status === 'ok';
    s.n++; s.g += ok ? d.g : f.g; s.sek += ok ? d.sek : f.sek; if (!ok) s.fertig = false;
  }
  return s;
}
let druckHolen = null;
async function holeDruck(neu) {
  // fragt für alle sichtbaren Teile nach; was noch geschnitten wird, kommt per Live-Ereignis
  if (druckHolen && !neu) return druckHolen;
  druckHolen = (async () => {
    for (const m of sichtbareTeile()) {
      const pf = m.userData.pfad;
      if (!neu && S.druck[pf]?.status === 'ok') continue;
      try { S.druck[pf] = await (await fetch(`/api/druck/${encodeURIComponent(S.projekt)}/${pf.split('/').map(encodeURIComponent).join('/')}`)).json(); } catch {}
    }
    druckHolen = null; zeigeDruck(true);
  })();
  return druckHolen;
}
function zeigeDruck(ohneHolen) {
  const el = $('#p-druck'); if (!el) return;
  const teile = sichtbareTeile();
  if (!ohneHolen && teile.some(m => S.druck[m.userData.pfad]?.status !== 'ok')) holeDruck();
  el.innerHTML = '';
  if (!teile.length) { el.innerHTML = '<p class="hinweis">Kein Teil sichtbar.</p>'; return; }
  const sum = druckSumme();
  const kopf = document.createElement('div'); kopf.className = 'druck-summe';
  kopf.innerHTML = `<div class="nc-readout"><span class="nc-readout__label">Zeit${sum.fertig ? '' : ' ~'}</span><span class="nc-readout__value">${dauer(sum.sek)}</span></div>
    <div class="nc-readout"><span class="nc-readout__label">Filament${sum.fertig ? '' : ' ~'}</span><span class="nc-readout__value">${fmt(sum.g, 0)} g</span></div>`;
  el.appendChild(kopf);
  const t = document.createElement('table'); t.className = 'druck';
  t.innerHTML = '<thead><tr><th>Teil</th><th>Zeit</th><th>g</th></tr></thead><tbody></tbody>';
  for (const m of teile) {
    const d = S.druck[m.userData.pfad], f = faustregel(m.geometry), ok = d?.status === 'ok';
    const aus = NICHT_GEDRUCKT.test(m.userData.datei);
    const tr = document.createElement('tr'); tr.className = (ok ? '' : 'schaetz') + (aus ? ' aus' : '');
    tr.innerHTML = '<td></td><td></td><td></td>';
    tr.children[0].textContent = m.userData.datei.replace(/\.stl$/, '');
    tr.children[1].textContent = ok ? dauer(d.sek) : '~' + dauer(f.sek);
    tr.children[2].textContent = ok ? fmt(d.g, 1) : '~' + fmt(f.g, 0);
    tr.title = aus ? 'nicht in der Summe: Attrappe oder Silikon, wird nicht gedruckt' : ok ? T('geschnitten: {0}{1}', d.profil, d.warnung ? T(' · Slicer meldet Warnungen') : '') : d?.status === 'fehler' ? T('Schneiden fehlgeschlagen: {0}', d.text) : T('Faustregel (Volumen {0} cm³) – wird geschnitten …', fmt(f.vol / 1000, 1));
    t.tBodies[0].appendChild(tr);
  }
  el.appendChild(t);
  const h = document.createElement('p'); h.className = 'hinweis';
  h.textContent = sum.fertig ? 'Jedes Teil einzeln geschnitten: Generic PLA kühl, 0,20 Standard, 15 % Füllung, ohne Stützen, Lage wie im STL. Auf einer Platte zusammen ist es etwas kürzer (ein Anlauf statt mehrerer).'
    : '~ = Faustregel aus Volumen und Oberfläche. Der Server schneidet die Teile im Hintergrund, die echten Werte ersetzen sie von selbst.';
  el.appendChild(h);
}

// ---------------------------------------------------------------- Konnektor zum Coop Deck (v1)
// Bezug: modell:<projekt>/<version>?teile=a,b&kam=…&modus=…&schnitt=x:12.3[&umkehren]&vergleich=…&art=…
// Ohne teile= sind alle Teile sichtbar. Das Deck behandelt den Bezug als undurchsichtigen String.
const DECK = { an: false, sitzung: null, letzter: '' };
const ohneStl = n => n.replace(/\.stl$/i, '');
function bezugJetzt() {
  if (!S.projekt || !S.A) return null;
  const q = new URLSearchParams();
  const alle = (version(S.A)?.dateien || []).map(d => d.name);
  const an = alle.filter(n => S.teile?.has(n));
  if (an.length < alle.length) q.set('teile', an.map(ohneStl).join(','));
  const k = kameraZustand();
  q.set('kam', [...k.position, ...k.target, ...k.up].join(','));
  if (S.ortho) { q.set('ortho', '1'); q.set('zoom', r2(kOrtho.zoom)); }
  q.set('modus', S.modus);
  const sw = schnittWert(); if (sw) { q.set('schnitt', `${sw.achse}:${sw.wert}`); if (sw.umkehren) q.set('umkehren', '1'); }
  if (S.B) { q.set('vergleich', S.B); q.set('art', S.art); }
  return `modell:${S.projekt}/${S.A}?${q.toString().replace(/%2C/g, ',').replace(/%3A/g, ':')}`;
}
function bezugLabel() {
  const alle = (version(S.A)?.dateien || []).map(d => d.name), an = alle.filter(n => S.teile?.has(n));
  return `${S.projekt} ${S.A}` + (an.length < alle.length ? ` · ${an.map(ohneStl).join(', ') || T('nichts sichtbar')}` : T(' · alle Teile'));
}
async function springeZu(ref) {
  if (ref && ref === bezugJetzt()) return true;
  const m = /^modell:([^/?]+)\/([^?]+)(?:\?(.*))?$/.exec(ref || '');
  if (!m) return false;
  const [, projekt, ver, qs] = m; const q = new URLSearchParams(qs || '');
  if (projekt !== S.projekt) { $('#projekt').value = projekt; await waehleProjekt(projekt); }
  const z = { version: ver, modus: q.get('modus') || undefined, vergleich: q.get('vergleich') || null };
  if (q.get('art')) z.vergleich_art = q.get('art');
  if (q.get('teile')) z.teile = q.get('teile').split(',').filter(Boolean).map(n => /\.stl$/i.test(n) ? n : n + '.stl');
  if (q.get('schnitt')) { const [a, w] = q.get('schnitt').split(':'); z.schnitt = { achse: a, wert: parseFloat(w), umkehren: q.has('umkehren') }; } else z.schnitt = null;
  const k = (q.get('kam') || '').split(',').map(Number);
  if (k.length === 9 && k.every(isFinite)) z.kamera = { position: k.slice(0, 3), target: k.slice(3, 6), up: k.slice(6, 9), ortho: q.get('ortho') === '1', zoom: q.get('zoom') ? +q.get('zoom') : undefined };
  else if (q.get('blick')) z.ansicht = q.get('blick');
  await uebernimm(z, true);
  return true;
}
window.coopSpringe = springeZu;
function zeigeVerknuepfung() {
  const b = $('#verknuepfen'); if (!b) return;
  if (DECK.an) $('#senden-hinweis').textContent = 'Legt Bild, Bezug, Marken und Notiz in die Rückmeldung des Decks; dort abschicken. Sie geht an die vordere Session.';
  b.hidden = !DECK.an;
  const v = DECK.sitzung?.verknuepft;
  b.classList.toggle('an', !!v);
  b.title = DECK.sitzung ? (v ? T('Verknüpft mit „{0}“ – erneut klicken übernimmt den jetzigen Stand', DECK.sitzung.titel) : T('Diesen Stand mit „{0}“ verknüpfen', DECK.sitzung.titel)) : 'Mit der vorderen Session verknüpfen';
}
function meldeBezug() {
  const ref = bezugJetzt();
  if (!ref || ref === DECK.letzter) return;
  DECK.letzter = ref;
  if (!NURBILD) history.replaceState(null, '', '#' + ref);
  if (DECK.an) window.coopDeck.bezug(ref, bezugLabel());
}
async function verbindeDeck() {
  if (window.coopDeck) {
    const b = await window.coopDeck.bereit().catch(() => null);
    if (b) {
      DECK.an = true; DECK.sitzung = b.sitzung;
      if (b.thema) { document.documentElement.dataset.theme = b.thema; setzeSeg('#thema', b.thema); themaFarben(); zeigeTeile(); }
      window.coopDeck.on('springe', ({ ref }) => springeZu(ref));
      window.coopDeck.on('sitzung', s => { DECK.sitzung = s; zeigeVerknuepfung(); });
      window.coopDeck.on('thema', ({ thema }) => { document.documentElement.dataset.theme = thema; setzeSeg('#thema', thema); themaFarben(); zeigeTeile(); neuZeichnen = true; });
    }
  }
  zeigeVerknuepfung();
  setInterval(() => { if (S.bereit) meldeBezug(); }, 800);   // gedrosselt: nur bei Änderung
}
$('#verknuepfen').onclick = async () => {
  meldeBezug();
  if (DECK.an) { await window.coopDeck.bezug(bezugJetzt(), bezugLabel()); const ok = await window.coopDeck.verknuepfen(); status(ok ? 'mit Session verknüpft' : 'Verknüpfen ging nicht', !!ok, !ok); }
};

// ---------------------------------------------------------------- Start
async function start() {
  S.ansichten = await (await fetch('/api/ansichten')).json();
  try { const fd = await (await fetch('/api/filamente')).json(); S.filamente = fd.filamente || []; S.oberflaechen = fd.oberflaechen || {}; } catch {}
  // die große Bibliothek kommt nach, ohne den Start aufzuhalten
  fetch('/api/verfuegbarkeit').then(r => r.json()).then(v => { VERF.stand = v.stand; for (const [k, w] of Object.entries(v.hersteller || {})) VERF.set(k.toLowerCase(), w); }).catch(() => {});
  fetch('/api/bibliothek').then(r => r.json()).then(b => { S.bib = b.filamente || []; BIB.stand = b.stand || ''; BIB.index = new Map(S.bib.map(f => [f.id, f])); wendeAn(); zeigeTeile(); if (!$('#bib').hidden) zeigeBibliothek(); }).catch(() => {});
  // Ansicht als Steuerkreuz: vorne in der Mitte, die Seiten dort, wo sie liegen
  const box_ = $('#ansichten');
  const PLATZ = { schraeg: ['Schräg', 1, 1], oben: ['Oben', 1, 2], 'schraeg-hinten': ['Schräg h.', 1, 3],
                  links: ['Links', 2, 1], vorne: ['Vorne', 2, 2], rechts: ['Rechts', 2, 3], unten: ['Unten', 3, 2], hinten: ['Hinten', 3, 3] };
  let frei = 4;
  for (const n of Object.keys(S.ansichten).filter(n => n[0] !== '_')) {
    const [txt, r, c] = PLATZ[n] || [n, frei++, 1];
    const b = document.createElement('button'); b.type = 'button'; b.textContent = txt; b.dataset.v = n;
    b.title = n === 'schraeg-hinten' ? 'Schräg von hinten' : txt; b.style.gridArea = `${r} / ${c}`;
    b.onclick = () => einpassen(blickRichtung(n)); box_.appendChild(b);
  }
  const ein = document.createElement('button'); ein.type = 'button'; ein.className = 'einpassen'; ein.style.gridArea = '3 / 1';
  ein.title = 'Einpassen, Blickrichtung bleibt  (F)'; ein.setAttribute('aria-label', 'Einpassen');
  ein.innerHTML = '<i class="ic" style="--i:url(/nc/icons/fit.svg)"></i><kbd>F</kbd>'; ein.onclick = () => einpassen(); box_.appendChild(ein);
  document.querySelectorAll('.nc-seg[id], .nc-tabs[id]').forEach(g => { const an = g.querySelector('.an'); if (an) setzeSeg('#' + g.id, an.dataset.v); });
  themaFarben();
  setzeSeg('#thema', document.documentElement.dataset.theme);
  seg('#thema', v => { document.documentElement.dataset.theme = v; ls.set('thema', v); themaFarben(); zeigeTeile(); });
  S.modus = url.get('modus') || ls.get('modus', 'ton'); setzeSeg('#modus', S.modus);
  if (url.get('art')) { S.art = url.get('art'); setzeSeg('#vergleich-art', S.art); }
  const projekte = await (await fetch('/api/projekte')).json();
  $('#projekt').innerHTML = projekte.map(p => `<option>${p.name}</option>`).join('');
  const p = url.get('projekt') || ls.get('projekt', null) || projekte[0]?.name;
  $('#projekt').value = p;
  groesse();
  requestAnimationFrame(schleife);
  if (p) await waehleProjekt(p);
  if (url.get('ortho')) wechsleProjektion(true);
  if (url.get('schnitt')) { const [a, w] = url.get('schnitt').split(':'); S.schnitt = { achse: a, wert: parseFloat(w), dreh: url.has('umkehren'), t: .5 }; setzeSeg('#schnitt-achse', a); $('#schnitt-dreh').checked = url.has('umkehren'); wendeAn(); }
  if (url.get('farben')) await uebernimm({ farben: JSON.parse(url.get('farben')), ...(url.get('modus') ? { modus: url.get('modus') } : {}) }, true);
  if (url.get('claude') && S.claude) { S.claudeZeigen = true; await uebernimm(S.claude, true); }
  if (url.get('feedback')) { const j = await (await fetch(`/f/${encodeURIComponent(S.projekt)}/cockpit/feedback/${url.get('feedback')}.json`)).json(); await uebernimm(j, false); }
  if (url.get('kamera')) setzeKamera(JSON.parse(url.get('kamera')));
  else if (url.get('ansicht')) einpassen(blickRichtung(url.get('ansicht')));
  if (url.get('reiter')) zeigeReiter(url.get('reiter'));
  else if ((S.info?.messen || []).some(b => !b.eingetragen)) zeigeReiter('messen');
  if (location.hash.startsWith('#modell:')) await springeZu(decodeURIComponent(location.hash.slice(1)));
  S.bereit = true; neuZeichnen = true;
  if (!NURBILD) verbindeDeck();
  if (!NURBILD && !url.has('ohnelive')) verbinde();   // ohnelive: Headless-Bild der ganzen Oberfläche
}
start().catch(e => { status('Fehler: ' + e.message); console.error(e); });
