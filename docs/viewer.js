// gas-plant-3d web viewer. Static, no build step. Contract: spec/contracts.md sections 3 and 4.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/addons/loaders/DRACOLoader.js';
import { CSS2DRenderer, CSS2DObject } from 'three/addons/renderers/CSS2DRenderer.js';
import { Sky } from 'three/addons/objects/Sky.js';

window.__plantStarted = true; // read by the inline guard in index.html

// ---------------------------------------------------------------- constants

const THREE_VERSION = '0.170.0';
const DRACO_PATH = `https://cdn.jsdelivr.net/npm/three@${THREE_VERSION}/examples/jsm/libs/draco/gltf/`;
const PARAMS = new URLSearchParams(location.search);
const IS_COARSE = window.matchMedia('(pointer: coarse)').matches;
const IS_PHONE = PARAMS.get('phone') === '1' || (IS_COARSE && Math.min(screen.width, screen.height) < 700);
const REDUCED_MOTION = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const MAX_PIXEL_RATIO = IS_PHONE ? 2 : 2;
const SHADOW_MAP = IS_PHONE ? 1024 : 2048;
const MAX_TEXTURE = IS_PHONE ? 1024 : 2048;
const MAX_LABELS = IS_PHONE ? 6 : 10;

const GREY = '#B9BCBF';            // pipe without flow (art_direction.md)
const FLOW_THRESHOLD = 0.03;       // flow / design below this counts as "no flow"
const FRONT_K = 4;                 // colour fronts travel at (real fluid velocity) / K in simulated time (contract 4b)
// Default densities (kg/m3) and phase until scenario.json carries density_kg_m3 and phase.
const DENSITY = { h2: 2, n2: 25, o2: 25, air: 5, natural_gas: 20, fuel_gas: 10, syngas: 8, nh3_syngas: 8, steam: 15, nh3: 640, water: 990 };
const FLAME_MAX_LENGTH = { H2_FLARE: 12, NH3_FLARE: 4 }; // m at full flame
const SPEEDS = [30, 60, 120];      // simulated seconds per real second
const WIND = new THREE.Vector3(0.7071, 0, -0.7071); // toward plant north east (three frame)

const FLUID_COLORS = {
  air: '#9CCBEA', o2: '#4DB6B0', n2: '#2F6BD8', natural_gas: '#D4A12A', fuel_gas: '#B9783A', syngas: '#D9967A',
  h2: '#D8382E', nh3_syngas: '#C25FB3', nh3: '#8A4FD0', steam: '#C9CDD2', water: '#4FA36A',
};
const CHART_ROWS = [
  { id: 'n2_to_synthesis', color: '#2F6BD8', dec: 1 },
  { id: 'h2_to_flare', color: '#D8382E', dec: 1 },
  { id: 'nh3_production', color: '#8A4FD0', dec: 0 },
];
// Label order when space is short (most important first).
const LABEL_RANK = ['ASU', 'N2_BACKUP', 'H2_FLARE', 'REFORMER', 'NH3_SYNTH', 'PSA', 'COOLING_WATER', 'SYNGAS_COMP', 'NH3_FLARE'];

const ROLE_FR = {
  ASU: "Sépare l'air en azote et en oxygène. L'azote part vers la synthèse d'ammoniac.",
  N2_BACKUP: "Azote liquide stocké sur place, réchauffé par des vaporiseurs à l'air ambiant pour remplacer la séparation d'air en cas d'arrêt.",
  DESULF: 'Retire le soufre du gaz naturel avant le reformage.',
  REFORMER: 'Four où le gaz naturel et la vapeur deviennent un gaz de synthèse riche en hydrogène.',
  CO_SHIFT: 'Transforme le monoxyde de carbone en hydrogène et en CO₂ avec de la vapeur.',
  PSA: "Purifie l'hydrogène par adsorption : il sort presque pur.",
  H2_FLARE: "Brûle l'hydrogène en trop quand le réseau n'est plus équilibré.",
  SYNGAS_COMP: "Comprime le mélange azote et hydrogène avant la synthèse.",
  NH3_SYNTH: "Réacteur où l'azote et l'hydrogène se combinent en ammoniac sous haute pression.",
  NH3_STARTUP_HEATER: 'Chauffe le réacteur de synthèse au démarrage.',
  REFRIG: "Refroidit l'ammoniac pour le liquéfier avant stockage.",
  NH3_RECOV: "Récupère l'ammoniac contenu dans les gaz de purge de la boucle.",
  NH3_FLARE: "Brûle l'ammoniac en cas de surpression de la boucle de synthèse.",
  STEAM_TURB: "Turbines entraînées par la vapeur produite dans l'usine.",
  BFW: "Prépare l'eau de chaudière qui sert à produire la vapeur.",
  POLISH: "Purifie l'eau et les condensats avant la chaudière.",
  COOLING_WATER: "Évacue la chaleur de l'usine dans l'air : le panache blanc est de la vapeur d'eau.",
  IA_PA: "Produit l'air comprimé des instruments et de l'usine.",
  SUBSTATION: "Poste électrique qui alimente l'usine.",
};
const STREAM_FR = {
  air_to_asu: "Air vers la séparation d'air", o2_export: 'Oxygène exporté', n2_to_syngas_comp: 'Azote vers la synthèse',
  n2_backup: 'Azote de secours', ng_feed: 'Gaz naturel (charge)', desulf_to_reformer: 'Gaz naturel désulfuré',
  ng_fuel: 'Gaz naturel (combustible)', high_btu_offgas: 'Gaz combustible riche', reformed_gas: 'Gaz reformé',
  shifted_gas: 'Gaz converti', h2_export: 'Hydrogène exporté', psa_offgas: 'Gaz résiduaire du PSA',
  h2_spillback: "Retour d'hydrogène", h2_to_syngas_comp: 'Hydrogène vers la synthèse', h2_to_flare: 'Hydrogène vers la torchère',
  nh3_syngas: 'Gaz de synthèse N₂ + H₂', startup_heat: 'Chauffage de démarrage', nh3_to_refrig: "Ammoniac vers le froid",
  refrig_to_nh3: "Retour d'ammoniac froid", nh3_export: 'Ammoniac produit', nh3_to_recovery: 'Purge vers la récupération',
  recovery_to_nh3: 'Retour de la récupération', nh3_fuel_gas: 'Gaz combustible de la boucle', nh3_synth_to_reformer: 'Vapeur de la synthèse',
  nh3_to_flare: "Ammoniac vers la torchère", reformer_steam: 'Vapeur du reformeur', steam_export: 'Vapeur exportée',
  bfw_to_reformer: 'Eau de chaudière (reformeur)', bfw_to_nh3_synth: 'Eau de chaudière (synthèse)', polish_to_bfw: 'Eau polie',
  ro_water: 'Eau osmosée', condensate: 'Condensats', river_water: 'Eau de rivière', air_to_iapa: 'Air des instruments',
};
// Units with a state shown on their label and fiche.
const UNIT_STATE = {
  ASU: { kind: 'running', on: 'en marche', off: "à l'arrêt", offDot: 'is-stop' },
  N2_BACKUP: { kind: 'running', on: 'en service', off: 'en attente', offDot: '' },
  H2_FLARE: { kind: 'flame', on: 'allumée', off: 'éteinte' },
  NH3_FLARE: { kind: 'flame', on: 'allumée', off: 'éteinte' },
};

const $ = (id) => document.getElementById(id);
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const smoothstep = (a, b, v) => { const t = clamp((v - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const v3 = (a) => new THREE.Vector3(a[0], a[1], a[2]);
const NBSP = ' ';
function fmt(value, decimals) {
  return value.toLocaleString('fr-FR', { minimumFractionDigits: decimals, maximumFractionDigits: decimals }).replace(/ /g, NBSP);
}
const clockText = (t) => `t = ${Math.floor(t / 60)}${NBSP}min`;

// ---------------------------------------------------------------- loader and fatal errors

const loaderEl = $('loader');
const loaderFill = $('loader-fill');
const loaderText = $('loader-text');

function setProgress(ratio) {
  const bar = loaderFill.parentElement;
  if (ratio == null) { bar.classList.add('is-indeterminate'); return; }
  bar.classList.remove('is-indeterminate');
  loaderFill.style.width = `${Math.round(clamp(ratio, 0, 1) * 100)}%`;
}
function fatal(message) {
  loaderFill.parentElement.style.visibility = 'hidden';
  loaderText.textContent = message;
  loaderEl.classList.remove('is-done');
}
async function fetchJSON(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`);
  return res.json();
}
function downscaleTexture(tex, maxSide) {
  const img = tex.image;
  if (!img || !img.width) return;
  const longest = Math.max(img.width, img.height);
  if (longest <= maxSide) return;
  const k = maxSide / longest;
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(img.width * k);
  canvas.height = Math.round(img.height * k);
  const ctx = canvas.getContext('2d');
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
  if (img.close) img.close();
  tex.image = canvas;
  tex.needsUpdate = true;
}

// ---------------------------------------------------------------- shaders

// Pipe material: neutral grey, and the fluid colour inside [uA, uB] along u (UV x). Fronts move by changing uA/uB.
function patchPipeMaterial(material, fluidColor) {
  material.color.set(GREY);
  material.emissive.set(0x000000);
  material.emissiveMap = null;
  material.map = null;
  material.metalness = 0.05;
  material.roughness = 0.5;
  const uniforms = {
    uA: { value: 0 }, uB: { value: 1 }, uOn: { value: 0 }, uInt: { value: 0 }, uSoft: { value: 0.01 },
    uFluid: { value: fluidColor.clone() },
  };
  material.userData.pipeUniforms = uniforms;
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, uniforms);
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying float vPipeU;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvPipeU = uv.x;');
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', `#include <common>
varying float vPipeU;
uniform float uA, uB, uOn, uInt, uSoft;
uniform vec3 uFluid;
float pipeInside() {
  float lo = uA <= 0.0005 ? 1.0 : smoothstep(uA - uSoft, uA + uSoft, vPipeU);
  float hi = uB >= 0.9995 ? 1.0 : 1.0 - smoothstep(uB - uSoft, uB + uSoft, vPipeU);
  return lo * hi * uOn;
}`)
      .replace('#include <color_fragment>', '#include <color_fragment>\nfloat pIn = pipeInside();\ndiffuseColor.rgb = mix(diffuseColor.rgb, uFluid, pIn);')
      .replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\ntotalEmissiveRadiance += uFluid * uInt * pIn;');
  };
  material.customProgramCacheKey = () => 'pipe-fill-1';
  material.needsUpdate = true;
}

const NOISE_GLSL = `
float h21(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float vnoise(vec2 p) {
  vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(h21(i), h21(i + vec2(1, 0)), f.x), mix(h21(i + vec2(0, 1)), h21(i + vec2(1, 1)), f.x), f.y);
}`;

function makeFlameMaterial() {
  return new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, toneMapped: false,
    uniforms: { uTime: { value: 0 }, uAlpha: { value: 1 } },
    vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
    fragmentShader: `${NOISE_GLSL}
varying vec2 vUv; uniform float uTime; uniform float uAlpha;
void main() {
  float y = vUv.y, x = (vUv.x - 0.5) * 2.0;
  float n = vnoise(vec2(x * 1.6 + 3.0, y * 3.0 - uTime * 1.7));
  float n2 = vnoise(vec2(x * 3.1, y * 6.0 - uTime * 2.9));
  float sway = (n - 0.5) * 0.7 * y;
  float width = pow(1.0 - y, 0.75) * 0.62 * smoothstep(0.0, 0.14, y + 0.05);
  float d = abs(x - sway) / max(width, 0.001);
  float body = 1.0 - smoothstep(0.35, 1.0, d);
  float tip = 1.0 - smoothstep(0.7, 1.0, y + (n2 - 0.5) * 0.25);
  float a = body * tip;
  vec3 core = vec3(1.0, 0.96, 0.78);
  vec3 edge = vec3(0.55, 0.72, 1.0);
  vec3 col = mix(edge, core, smoothstep(0.1, 0.75, 1.0 - d));
  gl_FragColor = vec4(col, a * 0.7 * uAlpha);
}`,
  });
}

function makePuffMaterial(tint) {
  return new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, toneMapped: false,
    uniforms: { uScale: { value: 600 }, uTint: { value: new THREE.Color(tint) } },
    vertexShader: `attribute float aSize; attribute float aAlpha; attribute float aSeed;
varying float vAlpha; varying float vSeed; uniform float uScale;
void main() {
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  gl_Position = projectionMatrix * mv;
  gl_PointSize = clamp(aSize * uScale / -mv.z, 0.0, 400.0);
  vAlpha = aAlpha; vSeed = aSeed;
}`,
    fragmentShader: `${NOISE_GLSL}
varying float vAlpha; varying float vSeed; uniform vec3 uTint;
void main() {
  vec2 p = gl_PointCoord - 0.5;
  float r = length(p) * 2.0;
  float n = vnoise(p * 4.0 + vSeed * 17.0);
  float a = smoothstep(1.0, 0.25, r + (n - 0.5) * 0.35) * vAlpha;
  if (a < 0.004) discard;
  gl_FragColor = vec4(uTint * (0.92 + 0.08 * n), a);
}`,
  });
}

// ---------------------------------------------------------------- puff system (plume and fog)

class PuffSystem {
  constructor(count, material) {
    this.count = count;
    this.pos = new Float32Array(count * 3);
    this.size = new Float32Array(count);
    this.alpha = new Float32Array(count);
    this.seed = new Float32Array(count);
    this.age = new Float32Array(count);
    this.life = new Float32Array(count);
    this.origin = new Float32Array(count * 3);
    this.geometry = new THREE.BufferGeometry();
    this.geometry.setAttribute('position', new THREE.BufferAttribute(this.pos, 3).setUsage(THREE.DynamicDrawUsage));
    this.geometry.setAttribute('aSize', new THREE.BufferAttribute(this.size, 1).setUsage(THREE.DynamicDrawUsage));
    this.geometry.setAttribute('aAlpha', new THREE.BufferAttribute(this.alpha, 1).setUsage(THREE.DynamicDrawUsage));
    this.geometry.setAttribute('aSeed', new THREE.BufferAttribute(this.seed, 1));
    this.geometry.boundingSphere = new THREE.Sphere(new THREE.Vector3(), 1e5);
    this.points = new THREE.Points(this.geometry, material);
    this.points.frustumCulled = false;
    this.points.renderOrder = 3;
    for (let i = 0; i < count; i++) this.seed[i] = Math.random();
  }
}

// ---------------------------------------------------------------- main

async function main() {
  const t0 = performance.now();
  await Promise.race([document.fonts ? document.fonts.load('600 14px Inter') : Promise.resolve(), new Promise((r) => setTimeout(r, 1500))]);
  const [meta, scen, layMeta] = await Promise.all([
    fetchJSON('viewer.json'),
    fetchJSON('scenario.json').catch(() => null),
    fetchJSON('layout_meta.json').catch(() => null),
  ]);
  if (meta.version !== 1) throw new Error(`Unsupported viewer.json version ${meta.version}`);
  const layNodes = (layMeta && layMeta.nodes) || {}; // fallback only: viewer.json nodes carry tag, evidence, label_priority
  const layRoutes = (layMeta && layMeta.routes) || {};
  const nodeInfo = (nid) => {
    const n = (meta.nodes || {})[nid] || {};
    const lm = layNodes[nid] || {};
    return { priority: n.label_priority || lm.priority || 1, evidence: n.evidence || lm.evidence || null, tag: n.tag || lm.tag || null };
  };

  // ------------------------------------------------------------ renderer, scene, camera

  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  } catch (err) {
    fatal('Votre navigateur ne sait pas afficher la 3D. Essayez Safari ou Chrome.');
    return;
  }
  let pixelRatio = Math.min(window.devicePixelRatio || 1, MAX_PIXEL_RATIO);
  renderer.setPixelRatio(pixelRatio);
  renderer.setSize(innerWidth, innerHeight);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.toneMappingExposure = 0.8;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.shadowMap.autoUpdate = false;
  $('stage').appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(38, innerWidth / innerHeight, 1, 14000);

  const bmin = v3(meta.bounds.min);
  const bmax = v3(meta.bounds.max);
  const center = bmin.clone().add(bmax).multiplyScalar(0.5);
  const sunDir = (() => {
    let d = meta.sun && meta.sun.direction ? v3(meta.sun.direction).normalize() : new THREE.Vector3(0.4, 0.67, 0.6).normalize();
    if (d.y < 0) d.negate(); // accept a light travel direction as well as a direction toward the sun
    return d;
  })();

  // Physical sky and the same sun.
  function configureSky(sky) {
    const u = sky.material.uniforms;
    u.turbidity.value = 2.6;
    u.rayleigh.value = 1.25;
    u.mieCoefficient.value = 0.0035;
    u.mieDirectionalG.value = 0.8;
    u.sunPosition.value.copy(sunDir);
  }
  const sky = new Sky();
  sky.scale.setScalar(10000);
  configureSky(sky);
  scene.add(sky);

  function buildEnvironment() {
    const envSky = new Sky();
    envSky.scale.setScalar(450000);
    configureSky(envSky);
    const envScene = new THREE.Scene();
    envScene.add(envSky);
    const pmrem = new THREE.PMREMGenerator(renderer);
    const previous = scene.environment;
    scene.environment = pmrem.fromScene(envScene, 0.02).texture;
    pmrem.dispose();
    envSky.geometry.dispose();
    envSky.material.dispose();
    if (previous) previous.dispose();
  }
  buildEnvironment();
  scene.environmentIntensity = 0.45;

  const haze = new THREE.Color('#D6E4F0');
  const homeSpan = bmax.clone().sub(bmin).length();
  scene.fog = new THREE.Fog(haze, homeSpan * 1.2, homeSpan * 12);

  const sun = new THREE.DirectionalLight(0xFFF2E0, 3.4);
  sun.castShadow = true;
  sun.shadow.mapSize.set(SHADOW_MAP, SHADOW_MAP);
  sun.shadow.bias = -0.0003;
  sun.shadow.normalBias = 0.35;
  scene.add(sun, sun.target);
  const hemi = new THREE.HemisphereLight(0xCFE0F2, 0x9A9486, 0.5);
  scene.add(hemi);

  // Grass beyond the model ground, fading into the haze at the horizon.
  const farGround = new THREE.Mesh(
    new THREE.PlaneGeometry(30000, 30000),
    new THREE.MeshStandardMaterial({ color: '#7E9A55', roughness: 1, metalness: 0 }),
  );
  farGround.rotation.x = -Math.PI / 2;
  farGround.position.set(center.x, -0.2, center.z);
  farGround.receiveShadow = true;
  scene.add(farGround);

  const labelRenderer = new CSS2DRenderer({ element: $('labels') });
  labelRenderer.setSize(innerWidth, innerHeight);

  // A lost WebGL context (phone memory pressure, tab switch) must come back by itself.
  renderer.domElement.addEventListener('webglcontextlost', (e) => e.preventDefault());
  renderer.domElement.addEventListener('webglcontextrestored', () => {
    buildEnvironment();
    shadowKey = '';
    renderer.shadowMap.needsUpdate = true;
    requestRender();
  });

  // ------------------------------------------------------------ load the model

  const draco = new DRACOLoader();
  draco.setDecoderPath(DRACO_PATH);
  const loader = new GLTFLoader();
  loader.setDRACOLoader(draco);
  const gltf = await new Promise((resolve, reject) => {
    loader.load('scene.glb', resolve, (e) => {
      if (e.lengthComputable && e.total > 0) setProgress((e.loaded / e.total) * 0.9);
      else setProgress(null);
    }, reject);
  });
  setProgress(0.94);
  loaderText.textContent = 'Construction de la scène';
  await new Promise((r) => setTimeout(r, 20));
  draco.dispose();
  const model = gltf.scene;
  scene.add(model);

  // Node lookup by exact glTF name (three.js strips some characters from node.name, userData.name keeps them).
  const byName = new Map();
  const maxAniso = Math.min(4, renderer.capabilities.getMaxAnisotropy());
  model.traverse((o) => {
    byName.set(o.userData && o.userData.name ? o.userData.name : o.name, o);
    if (!o.isMesh) return;
    const name = o.userData && o.userData.name ? o.userData.name : o.name;
    o.castShadow = name !== 'ground' && !name.startsWith('road_') && !name.startsWith('pad_') && !name.startsWith('rail_');
    o.receiveShadow = true;
    for (const mat of Array.isArray(o.material) ? o.material : [o.material]) {
      for (const key of ['map', 'normalMap', 'roughnessMap', 'metalnessMap', 'aoMap', 'emissiveMap']) {
        const tex = mat[key];
        if (tex) { downscaleTexture(tex, MAX_TEXTURE); tex.anisotropy = maxAniso; }
      }
    }
  });
  const meshesOf = (obj) => { const out = []; obj.traverse((m) => { if (m.isMesh) out.push(m); }); return out; };

  // ------------------------------------------------------------ scenario data

  const duration = scen ? (scen.time.duration_s || scen.time.t[scen.time.t.length - 1]) : 0;
  const step = scen ? scen.time.step_s : 1;
  const series = (arr, t) => {
    if (!arr || !arr.length) return 0;
    const f = clamp(t / step, 0, arr.length - 1);
    const i = Math.floor(f);
    const j = Math.min(i + 1, arr.length - 1);
    return arr[i] + (arr[j] - arr[i]) * (f - i);
  };
  // Drain rule shared with the video (blender/fronts.py, cut v2): a stream drains as soon as the unit at one of its
  // ends stops (its `running` series first falls under UNIT_STOP_LEVEL), not when its flow has already vanished.
  const UNIT_STOP_LEVEL = 0.98;
  const unitStopTime = {};
  for (const [uid, u] of Object.entries((scen && scen.units) || {})) {
    const run = u.running;
    if (!run) continue;
    for (let i = 1; i < run.length; i++) {
      if (run[i - 1] >= UNIT_STOP_LEVEL && UNIT_STOP_LEVEL > run[i]) {
        unitStopTime[uid] = (i - 1 + (run[i - 1] - UNIT_STOP_LEVEL) / (run[i - 1] - run[i])) * step;
        break;
      }
    }
  }
  const unitValue = (unit, key, t) => (scen && scen.units && scen.units[unit] && scen.units[unit][key] ? series(scen.units[unit][key], t) : null);
  const events = scen ? [...scen.events].sort((a, b) => a.t - b.t) : [];
  const gaugeById = new Map(scen ? scen.gauges.map((g) => [g.id, g]) : []);

  // ------------------------------------------------------------ pipes

  function estimateLength(geometry) {
    const uv = geometry.attributes.uv;
    const pos = geometry.attributes.position;
    if (!uv) return 0;
    const buckets = new Map();
    for (let i = 0; i < uv.count; i++) {
      const key = Math.round(uv.getX(i) * 1000);
      let b = buckets.get(key);
      if (!b) { b = { x: 0, y: 0, z: 0, n: 0 }; buckets.set(key, b); }
      b.x += pos.getX(i); b.y += pos.getY(i); b.z += pos.getZ(i); b.n++;
    }
    const keys = [...buckets.keys()].sort((a, b) => a - b);
    let length = 0;
    let prev = null;
    for (const k of keys) {
      const b = buckets.get(k);
      const p = new THREE.Vector3(b.x / b.n, b.y / b.n, b.z / b.n);
      if (prev) length += prev.distanceTo(p);
      prev = p;
    }
    return length;
  }

  const pipes = [];
  for (const [sid, s] of Object.entries(meta.streams || {})) {
    const obj = byName.get(s.node);
    if (!obj) { console.warn(`Pipe ${s.node} not found in the GLB`); continue; }
    const fluidColor = new THREE.Color(s.color || FLUID_COLORS[s.fluid] || '#888888');
    const pipe = { id: sid, fluid: s.fluid, color: fluidColor, from: s.from, to: s.to, meshes: [], uniforms: [], length: 0, hasUV: true,
      A: 0, B: 1, moving: false, ratio: 0, flow: 0, design: 1, area: 0.1, density: DENSITY[s.fluid] || 10 };
    for (const mesh of meshesOf(obj)) {
      mesh.material = mesh.material.clone(); // contract: one material per pipe, but never share by accident
      patchPipeMaterial(mesh.material, fluidColor);
      pipe.uniforms.push(mesh.material.userData.pipeUniforms);
      pipe.meshes.push(mesh);
      if (!mesh.geometry.attributes.uv) pipe.hasUV = false;
      pipe.length = Math.max(pipe.length, estimateLength(mesh.geometry));
    }
    if (s.length_m > 0) pipe.length = s.length_m; // exact length of the route, else estimated from the UVs
    if (!pipe.length) pipe.length = 100;
    // front speed uses the sized pipe (layout), as the video does; diameter_m is the enlarged rendered pipe
    const diameter = layRoutes[sid] || s.diameter_m || 0.4;
    pipe.area = Math.PI * diameter * diameter / 4;
    const sd = scen && scen.streams && scen.streams[sid];
    pipe.series = sd ? sd.mass_flow_t_h : null;
    const stops = [unitStopTime[s.from], unitStopTime[s.to]].filter((v) => v !== undefined);
    pipe.stopAt = stops.length ? Math.min(...stops) : null;
    if (sd && sd.density_kg_m3 > 0) pipe.density = sd.density_kg_m3;
    pipe.design = sd ? (sd.design_mass_flow_t_h > 0 ? sd.design_mass_flow_t_h : Math.max(1e-6, ...sd.mass_flow_t_h)) : 1;
    const soft = clamp(5 / pipe.length, 0.004, 0.05);
    for (const u of pipe.uniforms) u.uSoft.value = soft;
    pipes.push(pipe);
  }
  const pipeById = new Map(pipes.map((p) => [p.id, p]));

  function setPipeUniforms(p) {
    const active = p.A < p.B - 1e-4 ? 1 : 0;
    const intensity = 0.5 * clamp(p.ratio, 0, 1);
    for (const u of p.uniforms) {
      u.uA.value = p.A; u.uB.value = p.B; u.uOn.value = active; u.uInt.value = intensity;
    }
  }
  function updatePipe(p, t, dt, snap) {
    p.flow = p.series ? series(p.series, t) : 0;
    p.ratio = clamp(p.flow / p.design, 0, 1.3);
    const stopped = p.stopAt !== null && t >= p.stopAt; // an end unit has stopped: drain, as in the video
    const flowing = p.ratio > FLOW_THRESHOLD && !stopped;
    if (snap || !p.hasUV) {
      p.A = flowing ? 0 : 1; p.B = 1; p.moving = false;
    } else {
      // Fill: real velocity = mass flow / (density x area), the head moves at velocity / K in simulated time.
      // Drain: the tail moves at the design velocity / K, as in the video (blender/fronts.py).
      const toU = (flow) => (flow * (1000 / 3600) / (p.density * p.area) / FRONT_K) * dt / p.length;
      const v = flowing ? toU(Math.max(p.flow, 0.05 * p.design)) : toU(p.design); // u advanced this frame
      if (flowing) {
        if (p.A >= p.B - 1e-4) { p.A = 0; p.B = 0; } // empty pipe: fill again from the source
        p.A = Math.max(0, p.A - v);
        p.B = Math.min(1, p.B + v);
        p.moving = p.A > 0 || p.B < 1;
      } else {
        p.A = Math.min(1, p.A + v); // the colour drains from the source toward the destination
        if (p.A >= p.B) { p.A = 1; p.B = 1; }
        p.moving = p.A < p.B;
      }
    }
    setPipeUniforms(p);
  }

  // ------------------------------------------------------------ flames

  const flameMaterial = makeFlameMaterial();
  const flames = [];
  for (const [node, pos] of Object.entries(meta.flames || {})) {
    const geo = new THREE.PlaneGeometry(1, 1);
    geo.translate(0, 0.5, 0);
    const mesh = new THREE.Mesh(geo, flameMaterial.clone());
    mesh.position.set(pos[0], pos[1], pos[2]);
    mesh.renderOrder = 4;
    mesh.visible = false;
    mesh.frustumCulled = false;
    scene.add(mesh);
    const light = new THREE.PointLight(0xFFD9A8, 0, 70, 2);
    light.position.set(pos[0], pos[1] + 3, pos[2]);
    scene.add(light);
    flames.push({ node, mesh, light, level: 0, maxLength: FLAME_MAX_LENGTH[node] || 6, seed: Math.random() * 100 });
  }
  let flameActive = false;
  function updateFlames(t, time) {
    flameActive = false;
    for (const f of flames) {
      const level = clamp(unitValue(f.node, 'flame', t) || 0, 0, 1);
      f.level = level;
      const on = level > 0.01;
      f.mesh.visible = on;
      if (on) {
        flameActive = true;
        const flicker = REDUCED_MOTION ? 1 : 1 + 0.07 * Math.sin(time * 5.3 + f.seed) + 0.04 * Math.sin(time * 11.7 + f.seed * 2);
        const length = f.maxLength * level * flicker;
        f.mesh.scale.set(Math.max(0.6, 0.36 * length), Math.max(0.3, length), 1);
        f.mesh.material.uniforms.uTime.value = REDUCED_MOTION ? 0 : time + f.seed;
        f.mesh.material.uniforms.uAlpha.value = clamp(level * 4, 0, 1);
        f.mesh.rotation.y = Math.atan2(camera.position.x - f.mesh.position.x, camera.position.z - f.mesh.position.z);
      }
      f.light.intensity = on ? 450 * level * (REDUCED_MOTION ? 1 : flickerLight(time, f.seed)) : 0;
    }
  }
  const flickerLight = (time, seed) => 0.9 + 0.1 * Math.sin(time * 9 + seed);

  // ------------------------------------------------------------ plume and fog

  const puffTint = '#F6F8FA';
  const plumeSystems = (meta.plumes || []).map((p) => {
    const sys = new PuffSystem(46, makePuffMaterial(puffTint));
    for (let i = 0; i < sys.count; i++) {
      sys.life[i] = 15 + sys.seed[i] * 5;
      sys.age[i] = REDUCED_MOTION ? sys.life[i] * 0.55 * sys.seed[i] + 2 : sys.life[i] * ((i * 0.618) % 1);
      sys.origin[i * 3] = p[0] + (Math.random() - 0.5) * 16;
      sys.origin[i * 3 + 1] = p[1];
      sys.origin[i * 3 + 2] = p[2] + (Math.random() - 0.5) * 4;
    }
    scene.add(sys.points);
    return sys;
  });
  const fogSystems = (meta.fogs || []).map((p) => {
    const sys = new PuffSystem(70, makePuffMaterial('#FFFFFF'));
    for (let i = 0; i < sys.count; i++) {
      sys.life[i] = 8 + sys.seed[i] * 4;
      sys.age[i] = sys.life[i] * ((i * 0.618) % 1);
      sys.origin[i * 3] = p[0] + (Math.random() - 0.5) * 14;
      sys.origin[i * 3 + 1] = p[1] + Math.random() * 1.2;
      sys.origin[i * 3 + 2] = p[2] + (Math.random() - 0.5) * 6;
    }
    scene.add(sys.points);
    return sys;
  });
  let fogActivity = 0;
  const backupPipe = pipeById.get('n2_backup');

  function updatePuffs(dt) {
    if (REDUCED_MOTION) dt = 0;
    for (const sys of plumeSystems) {
      for (let i = 0; i < sys.count; i++) {
        sys.age[i] += dt;
        if (sys.age[i] > sys.life[i]) sys.age[i] -= sys.life[i];
        const a = sys.age[i], k = a / sys.life[i];
        sys.pos[i * 3] = sys.origin[i * 3] + WIND.x * a * 2.4;
        sys.pos[i * 3 + 1] = sys.origin[i * 3 + 1] + 4.2 * Math.pow(a, 0.8);
        sys.pos[i * 3 + 2] = sys.origin[i * 3 + 2] + WIND.z * a * 2.4;
        sys.size[i] = 7 + 16 * Math.sqrt(k);
        sys.alpha[i] = 0.5 * smoothstep(0, 0.08, k) * Math.pow(1 - k, 1.3);
      }
      sys.geometry.attributes.position.needsUpdate = true;
      sys.geometry.attributes.aSize.needsUpdate = true;
      sys.geometry.attributes.aAlpha.needsUpdate = true;
    }
    for (const sys of fogSystems) {
      let live = 0;
      for (let i = 0; i < sys.count; i++) {
        const gate = (i + 0.5) / sys.count <= fogActivity;
        sys.age[i] += dt;
        if (sys.age[i] > sys.life[i]) {
          if (gate) { sys.age[i] -= sys.life[i]; } else { sys.age[i] = sys.life[i] + 1; }
        }
        if (sys.age[i] > sys.life[i]) { sys.alpha[i] = 0; sys.pos[i * 3 + 1] = -1000; continue; }
        live++;
        const a = sys.age[i], k = a / sys.life[i];
        sys.pos[i * 3] = sys.origin[i * 3] + WIND.x * a * 0.9 + Math.sin(a * 0.5 + sys.seed[i] * 6) * 1.2;
        sys.pos[i * 3 + 1] = sys.origin[i * 3 + 1] + 0.35 * a;
        sys.pos[i * 3 + 2] = sys.origin[i * 3 + 2] + WIND.z * a * 0.9;
        sys.size[i] = 4 + 7 * Math.sqrt(k);
        sys.alpha[i] = 0.55 * smoothstep(0, 0.12, k) * Math.pow(1 - k, 1.2);
      }
      sys.live = live;
      sys.geometry.attributes.position.needsUpdate = true;
      sys.geometry.attributes.aSize.needsUpdate = true;
      sys.geometry.attributes.aAlpha.needsUpdate = true;
    }
  }
  function puffScale() {
    const s = (renderer.domElement.height / 2) / Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
    for (const sys of [...plumeSystems, ...fogSystems]) sys.points.material.uniforms.uScale.value = s;
  }

  // ------------------------------------------------------------ selectable units and labels

  const nodes = meta.nodes || {};
  const pickables = [];
  const meshNode = new Map();
  for (const [nid, n] of Object.entries(nodes)) {
    for (const name of n.objects || []) {
      const obj = byName.get(name);
      if (!obj) continue;
      for (const m of meshesOf(obj)) { pickables.push(m); meshNode.set(m, nid); }
    }
  }

  const labels = [];
  for (const [nid, n] of Object.entries(nodes)) {
    const priority = nodeInfo(nid).priority;
    if (priority >= 3 || !n.label_anchor) continue;
    const el = document.createElement('div');
    el.className = 'tag';
    el.style.pointerEvents = 'auto';
    el.innerHTML = '<span class="dot"></span><span class="name"></span><span class="state"></span>';
    el.querySelector('.name').textContent = n.label_fr || nid;
    el.addEventListener('click', (e) => { e.stopPropagation(); select(nid); });
    const obj = new CSS2DObject(el);
    obj.center.set(0.5, 1);
    // A flare label sits above the longest possible flame, not on it.
    const flamePos = meta.flames && meta.flames[nid];
    const anchorY = flamePos ? Math.max(n.label_anchor[1], flamePos[1] + (FLAME_MAX_LENGTH[nid] || 6) + 4) : n.label_anchor[1];
    obj.position.set(n.label_anchor[0], anchorY, n.label_anchor[2]);
    scene.add(obj);
    const rank = LABEL_RANK.indexOf(nid);
    labels.push({ nid, el, obj, priority, rank: rank < 0 ? 99 : rank, w: 0, h: 0, stateText: '', dotClass: '', shown: null });
  }
  function measureLabels() {
    for (const l of labels) { l.w = l.el.offsetWidth; l.h = l.el.offsetHeight + 10; }
  }
  if (document.fonts) document.fonts.ready.then(() => { measureLabels(); requestRender(); });

  function updateLabelStates(t) {
    for (const l of labels) {
      const us = UNIT_STATE[l.nid];
      let text = '';
      let dot = '';
      if (us && scen) {
        const v = unitValue(l.nid, us.kind === 'running' ? 'running' : 'flame', t);
        if (v !== null) {
          const on = us.kind === 'running' ? v >= 0.5 : v > 0.01;
          text = on ? us.on : us.off;
          dot = us.kind === 'flame' ? (on ? 'is-flame' : '') : (on ? 'is-ok' : us.offDot);
        }
      }
      if (text !== l.stateText || dot !== l.dotClass) {
        l.stateText = text; l.dotClass = dot;
        l.el.querySelector('.state').textContent = text;
        const d = l.el.querySelector('.dot');
        d.className = `dot ${dot}`;
        l.el.classList.toggle('has-dot', Boolean(text));
        l.w = l.el.offsetWidth; l.h = l.el.offsetHeight + 10;
      }
    }
  }

  const _p = new THREE.Vector3();
  function layoutLabels() {
    const W = innerWidth, H = innerHeight;
    const items = [];
    for (const l of labels) {
      if (!l.w && l.el.offsetWidth) { l.w = l.el.offsetWidth; l.h = l.el.offsetHeight + 10; }
      _p.copy(l.obj.position).project(camera);
      const dist = camera.position.distanceTo(l.obj.position);
      const inView = _p.z > -1 && _p.z < 1 && Math.abs(_p.x) < 1.05 && Math.abs(_p.y) < 1.05;
      const x = (_p.x * 0.5 + 0.5) * W - 0 + 0;
      const y = (-_p.y * 0.5 + 0.5) * H;
      const near = l.priority === 2 ? dist < homeDistance * 0.6 : true;
      items.push({ l, x, y, dist, ok: inView && near });
    }
    const topInset = topBottomInsets.top, botInset = topBottomInsets.bottom;
    items.sort((a, b) => (a.l.nid === selected ? -1 : 0) - (b.l.nid === selected ? -1 : 0) || a.l.priority - b.l.priority || a.l.rank - b.l.rank || a.dist - b.dist);
    const placed = [];
    let shown = 0;
    for (const it of items) {
      const l = it.l;
      let visible = it.ok && shown < MAX_LABELS;
      if (visible) {
        const w = l.w || 90, h = l.h || 30;
        const r = { x0: it.x - w / 2 - 4, x1: it.x + w / 2 + 4, y0: it.y - h - 4, y1: it.y + 2 };
        // keep out of the top card and the bottom stack
        if (r.y0 < topInset || r.y1 > H - botInset || r.x0 < 4 || r.x1 > W - 4) visible = false;
        if (visible && l.nid !== selected && placed.some((p) => r.x0 < p.x1 && r.x1 > p.x0 && r.y0 < p.y1 && r.y1 > p.y0)) visible = false;
        if (visible) { placed.push(r); shown++; }
      }
      if (visible !== l.shown) { l.shown = visible; l.el.classList.toggle('is-hidden', !visible); }
    }
  }
  const topBottomInsets = { top: 130, bottom: 220 };
  function measureUi() {
    const top = $('top').getBoundingClientRect();
    const bottom = $('bottom').getBoundingClientRect();
    topBottomInsets.top = top.bottom + 4;
    topBottomInsets.bottom = innerHeight - bottom.top + 4;
    document.documentElement.style.setProperty('--bottom-h', `${Math.round(innerHeight - bottom.top)}px`);
    for (const l of labels) { l.w = l.el.offsetWidth; l.h = l.el.offsetHeight + 10; }
  }

  // ------------------------------------------------------------ camera, controls, tweening

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.09;
  controls.rotateSpeed = IS_COARSE ? 0.7 : 0.9;
  controls.zoomSpeed = 0.9;
  controls.panSpeed = 0.9;
  controls.screenSpacePanning = false;
  controls.maxPolarAngle = 1.5;
  controls.minPolarAngle = 0.12;
  controls.touches = { ONE: THREE.TOUCH.ROTATE, TWO: THREE.TOUCH.DOLLY_PAN };
  controls.mouseButtons = { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN };

  function homePose() {
    const compact = innerWidth / innerHeight < 0.85;
    const h = (compact && meta.camera.home_phone) || meta.camera.home;
    return { position: v3(h.position), target: v3(h.target) };
  }
  let homeDistance = 300;
  function updateLimits() {
    const hp = meta.camera.home;
    const hq = meta.camera.home_phone || hp;
    homeDistance = Math.max(v3(hp.position).distanceTo(v3(hp.target)), v3(hq.position).distanceTo(v3(hq.target)));
    controls.minDistance = 10;
    controls.maxDistance = homeDistance * 2;
  }
  updateLimits();

  let tween = null;
  const _s = new THREE.Spherical();
  function flyTo(position, target, duration = 1.2) {
    if (REDUCED_MOTION || duration <= 0) {
      controls.target.copy(target);
      camera.position.copy(position);
      controls.update();
      tween = null;
      requestRender();
      return;
    }
    const from = new THREE.Spherical().setFromVector3(camera.position.clone().sub(controls.target));
    const to = new THREE.Spherical().setFromVector3(position.clone().sub(target));
    let dTheta = to.theta - from.theta;
    dTheta = Math.atan2(Math.sin(dTheta), Math.cos(dTheta)); // shortest way round
    tween = { t: 0, duration, fromTarget: controls.target.clone(), toTarget: target.clone(), from, to, dTheta };
  }
  function updateTween(dt) {
    if (!tween) return false;
    tween.t = Math.min(1, tween.t + dt / tween.duration);
    const e = easeInOut(tween.t);
    controls.target.lerpVectors(tween.fromTarget, tween.toTarget, e);
    _s.radius = THREE.MathUtils.lerp(tween.from.radius, tween.to.radius, e);
    _s.phi = THREE.MathUtils.lerp(tween.from.phi, tween.to.phi, e);
    _s.theta = tween.from.theta + tween.dTheta * e;
    camera.position.setFromSpherical(_s).add(controls.target);
    if (tween.t >= 1) tween = null;
    return true;
  }
  function flyHome(duration) {
    const h = homePose();
    flyTo(h.position, h.target, duration);
  }

  let interacted = false;
  controls.addEventListener('start', () => { tween = null; interacted = true; hideHint(); });
  controls.addEventListener('change', requestRender);

  const limitMin = bmin.clone().sub(new THREE.Vector3(60, 0, 60));
  const limitMax = bmax.clone().add(new THREE.Vector3(60, 0, 60));
  function enforceLimits() {
    const t = controls.target;
    const cx = clamp(t.x, limitMin.x, limitMax.x), cz = clamp(t.z, limitMin.z, limitMax.z), cy = clamp(t.y, 0, 60);
    if (cx !== t.x || cz !== t.z || cy !== t.y) {
      camera.position.add(new THREE.Vector3(cx - t.x, cy - t.y, cz - t.z));
      t.set(cx, cy, cz);
    }
    if (camera.position.y < 1.5) camera.position.y = 1.5;
  }

  // View offset keeps the selected unit out from under the fiche.
  const viewOffset = { x: 0, y: 0, tx: 0, ty: 0 };
  function applyViewOffset() {
    const W = innerWidth, H = innerHeight;
    if (Math.abs(viewOffset.x) < 0.5 && Math.abs(viewOffset.y) < 0.5 && viewOffset.tx === 0 && viewOffset.ty === 0) {
      if (camera.view && camera.view.enabled) { camera.clearViewOffset(); }
      return;
    }
    camera.setViewOffset(W, H, viewOffset.x, viewOffset.y, W, H);
  }
  function updateViewOffset(dt) {
    const k = REDUCED_MOTION ? 1 : 1 - Math.exp(-dt * 9);
    const dx = viewOffset.tx - viewOffset.x, dy = viewOffset.ty - viewOffset.y;
    if (Math.abs(dx) < 0.5 && Math.abs(dy) < 0.5) {
      if (viewOffset.x !== viewOffset.tx || viewOffset.y !== viewOffset.ty) { viewOffset.x = viewOffset.tx; viewOffset.y = viewOffset.ty; applyViewOffset(); return true; }
      return false;
    }
    viewOffset.x += dx * k; viewOffset.y += dy * k;
    applyViewOffset();
    return true;
  }
  function setViewOffsetTarget() {
    const f = $('fiche');
    if (!selected || f.hidden) { viewOffset.tx = 0; viewOffset.ty = 0; return; }
    const r = f.getBoundingClientRect();
    if (innerWidth > 700) { viewOffset.tx = (r.width + 24) / 2; viewOffset.ty = 0; }
    else {
      const free0 = topBottomInsets.top, free1 = r.top;
      viewOffset.tx = 0;
      viewOffset.ty = Math.max(0, innerHeight / 2 - (free0 + free1) / 2);
    }
  }

  // ------------------------------------------------------------ shadows

  const lightAxes = { x: new THREE.Vector3(), y: new THREE.Vector3(), z: sunDir.clone() };
  lightAxes.x.crossVectors(new THREE.Vector3(0, 1, 0), lightAxes.z).normalize();
  lightAxes.y.crossVectors(lightAxes.z, lightAxes.x).normalize();
  const corners = [];
  for (const x of [bmin.x, bmax.x]) for (const y of [bmin.y, bmax.y]) for (const z of [bmin.z, bmax.z]) corners.push(new THREE.Vector3(x, y, z));
  let shadowKey = '';
  // Fit the shadow frustum to the whole model, or to a disc around the view target when zoomed in.
  function updateShadowFit() {
    const dist = camera.position.distanceTo(controls.target);
    const full = dist > homeDistance * 0.55;
    const R = full ? Infinity : clamp(dist * 1.1 + 35, 70, 1e6);
    const key = full ? 'full' : `${Math.round(controls.target.x / (R * 0.2))},${Math.round(controls.target.z / (R * 0.2))},${Math.round(R / 20)}`;
    if (key === shadowKey) return;
    shadowKey = key;
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity, minZ = Infinity, maxZ = -Infinity;
    for (const c of corners) {
      const rel = c.clone().sub(center);
      const lx = rel.dot(lightAxes.x), ly = rel.dot(lightAxes.y), lz = rel.dot(lightAxes.z);
      minX = Math.min(minX, lx); maxX = Math.max(maxX, lx); minY = Math.min(minY, ly); maxY = Math.max(maxY, ly);
      minZ = Math.min(minZ, lz); maxZ = Math.max(maxZ, lz);
    }
    if (!full) {
      const rel = controls.target.clone().sub(center);
      const cx = rel.dot(lightAxes.x), cy = rel.dot(lightAxes.y);
      minX = Math.max(minX, cx - R); maxX = Math.min(maxX, cx + R); minY = Math.max(minY, cy - R); maxY = Math.min(maxY, cy + R);
      if (minX > maxX || minY > maxY) { minX = cx - R; maxX = cx + R; minY = cy - R; maxY = cy + R; }
    }
    const pad = 6, lightDist = 900;
    sun.position.copy(center).addScaledVector(sunDir, lightDist);
    sun.target.position.copy(center);
    sun.target.updateMatrixWorld();
    sun.updateMatrixWorld();
    const cam = sun.shadow.camera;
    cam.left = minX - pad; cam.right = maxX + pad; cam.bottom = minY - pad; cam.top = maxY + pad;
    cam.near = Math.max(1, lightDist - maxZ - 20);
    cam.far = lightDist - minZ + 20;
    cam.updateProjectionMatrix();
    renderer.shadowMap.needsUpdate = true;
  }

  // ------------------------------------------------------------ selection and fiche

  let selected = null;
  const footprintGeometry = new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2);
  const footprintMaterial = new THREE.MeshBasicMaterial({ color: 0xE8B931, transparent: true, opacity: 0.55, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2, toneMapped: false });
  const footprints = new THREE.Group(); // one yellow pad under each object of the selected unit
  footprints.visible = false;
  footprints.renderOrder = 2;
  scene.add(footprints);
  function showFootprints(nid) {
    footprints.clear();
    for (const name of nodes[nid].objects || []) {
      const obj = byName.get(name);
      if (!obj) continue;
      const b = new THREE.Box3().setFromObject(obj);
      const size = b.getSize(new THREE.Vector3()), c = b.getCenter(new THREE.Vector3());
      const pad = new THREE.Mesh(footprintGeometry, footprintMaterial);
      pad.position.set(c.x, 0.25, c.z);
      pad.scale.set(size.x + 5, 1, size.z + 5);
      pad.renderOrder = 2;
      footprints.add(pad);
    }
    footprints.visible = footprints.children.length > 0;
  }
  // The object of a unit that sits under its label anchor: where the camera goes.
  function mainBox(nid) {
    const a = nodes[nid].label_anchor;
    let best = null, bestD = Infinity;
    for (const name of nodes[nid].objects || []) {
      const obj = byName.get(name);
      if (!obj) continue;
      const b = new THREE.Box3().setFromObject(obj);
      const c = b.getCenter(new THREE.Vector3());
      const d = a ? Math.hypot(c.x - a[0], c.z - a[2]) : 0;
      if (d < bestD) { bestD = d; best = b; }
    }
    return best;
  }

  const streamRows = [];
  const ficheEl = $('fiche');
  function streamName(sid) { return STREAM_FR[sid] || sid.replace(/_/g, ' '); }

  function select(nid, { fly = true } = {}) {
    if (!nodes[nid]) return;
    selected = nid;
    const n = nodes[nid];
    const lm = nodeInfo(nid);
    $('fiche-title').textContent = n.label_fr || nid;
    const chip = $('fiche-evidence');
    if (lm && lm.evidence) {
      const labelled = lm.evidence === 'labelled';
      chip.textContent = labelled ? 'lu sur le plan' : 'déduit';
      chip.classList.toggle('is-inferred', !labelled);
      chip.title = labelled ? 'Le repère est écrit sur le plan Uhde.' : 'Le repère est déduit de la numérotation Uhde, il n\'est pas écrit sur le plan.';
      chip.hidden = false;
    } else chip.hidden = true;
    $('fiche-tag').textContent = lm && lm.tag ? `repère ${lm.tag}` : '';
    $('fiche-role').textContent = n.description_fr || ROLE_FR[nid] || '';

    // Streams that touch this unit.
    const list = $('fiche-values');
    list.textContent = '';
    streamRows.length = 0;
    const related = pipes.filter((p) => p.from === nid || p.to === nid).sort((a, b) => b.design - a.design).slice(0, 8);
    for (const p of related) {
      const li = document.createElement('li');
      li.innerHTML = '<span class="sw"></span><span class="nm"></span><span class="v"></span>';
      li.querySelector('.sw').style.background = `#${p.color.getHexString()}`;
      li.querySelector('.nm').innerHTML = '';
      const nm = li.querySelector('.nm');
      nm.append(streamName(p.id) + ' ');
      const dir = document.createElement('span');
      dir.className = 'dir';
      dir.textContent = p.to === nid ? '(entrée)' : '(sortie)';
      nm.append(dir);
      list.append(li);
      streamRows.push({ pipe: p, v: li.querySelector('.v'), last: '' });
    }
    $('fiche-values-head').hidden = !related.length || !scen;
    list.hidden = !related.length || !scen;
    ficheEl.hidden = false;
    $('bottom').classList.add('has-fiche');
    refreshFiche(true);

    for (const l of labels) l.el.classList.toggle('is-selected', l.nid === nid);
    showFootprints(nid);
    const box = mainBox(nid);
    if (box) {
      const size = box.getSize(new THREE.Vector3());
      const c = box.getCenter(new THREE.Vector3());
      if (fly) {
        const ext = Math.max(size.x, size.z, size.y * 0.8);
        const radius = clamp(Math.max(ext, size.y) * 2.2 + 25, 50, homeDistance * 0.85);
        const target = new THREE.Vector3(c.x, Math.min(size.y * 0.5, 26), c.z);
        const cur = new THREE.Spherical().setFromVector3(camera.position.clone().sub(controls.target));
        const phi = clamp(cur.phi, 0.7, 1.15);
        const pos = new THREE.Vector3().setFromSpherical(new THREE.Spherical(radius, phi, cur.theta)).add(target);
        flyTo(pos, target, 1.1);
      }
    }
    measureUi();
    requestAnimationFrame(() => { measureUi(); setViewOffsetTarget(); requestRender(); });
    hideHint();
    requestRender();
  }
  function closeFiche() {
    if (!selected) return;
    selected = null;
    ficheEl.hidden = true;
    $('bottom').classList.remove('has-fiche');
    footprints.visible = false;
    for (const l of labels) l.el.classList.remove('is-selected');
    viewOffset.tx = 0; viewOffset.ty = 0;
    requestAnimationFrame(() => { measureUi(); requestRender(); });
    requestRender();
  }
  function refreshFiche(force) {
    if (!selected) return;
    const t = player.t;
    const us = UNIT_STATE[selected];
    let stateText = '';
    if (us && scen) {
      const v = unitValue(selected, us.kind === 'running' ? 'running' : 'flame', t);
      if (v !== null) {
        if (us.kind === 'running') stateText = `État : ${v >= 0.5 ? us.on : us.off}`;
        else stateText = v > 0.01 ? `Torchère ${us.on} (${Math.round(v * 100)}${NBSP}% de la flamme maximale)` : `Torchère ${us.off}`;
      }
    }
    const st = $('fiche-state');
    if (st.textContent !== stateText) st.textContent = stateText;
    for (const r of streamRows) {
      const text = `${fmt(r.pipe.flow, r.pipe.flow >= 100 ? 0 : 1)}${NBSP}t/h`;
      if (force || text !== r.last) { r.v.textContent = text; r.last = text; }
    }
  }

  // Tap on the 3D model picks a unit; a drag does not.
  const raycaster = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  let down = null;
  renderer.domElement.addEventListener('pointerdown', (e) => { down = { x: e.clientX, y: e.clientY, t: performance.now() }; });
  renderer.domElement.addEventListener('pointerup', (e) => {
    if (!down) return;
    const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y);
    const dur = performance.now() - down.t;
    down = null;
    if (moved > 8 || dur > 500) return;
    pickAt(e.clientX, e.clientY);
  });
  function pickAt(cx, cy) {
    ndc.set((cx / innerWidth) * 2 - 1, -(cy / innerHeight) * 2 + 1);
    camera.updateMatrixWorld();
    raycaster.setFromCamera(ndc, camera);
    const hit = raycaster.intersectObjects(pickables, false)[0];
    if (hit) select(meshNode.get(hit.object));
    else closeFiche();
  }
  $('fiche-close').addEventListener('click', closeFiche);
  addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { if (!$('sources').hidden) closeSources(); else closeFiche(); }
  });

  // ------------------------------------------------------------ hint, sources, home

  let hintTimer = 0;
  function showHint() {
    $('hint').classList.add('is-on');
    hintTimer = setTimeout(hideHint, 9000);
  }
  function hideHint() { clearTimeout(hintTimer); $('hint').classList.remove('is-on'); }
  $('btn-home').addEventListener('click', () => { closeFiche(); flyHome(1.3); });

  function openSources() { $('sources').hidden = false; $('sources-close').focus(); }
  function closeSources() { $('sources').hidden = true; $('btn-sources').focus(); }
  $('btn-sources').addEventListener('click', openSources);
  $('sources-close').addEventListener('click', closeSources);
  $('sources').addEventListener('click', (e) => { if (e.target === $('sources')) closeSources(); });
  if (scen) {
    const m = scen.meta || {};
    $('sources-sim').textContent = `Simulation avec ${m.tool || 'DWSIM'}. Les valeurs sont plausibles, ce ne sont pas celles de l'usine réelle.`;
    if (m.method) { $('sources-method').textContent = m.method; $('sources-method').hidden = false; }
    if (m.assumptions_fr && m.assumptions_fr.length) {
      const ul = $('sources-assumptions');
      for (const a of m.assumptions_fr) { const li = document.createElement('li'); li.textContent = a; ul.append(li); }
      ul.hidden = false;
    }
  }
  if (meta.credits_fr && meta.credits_fr.length) {
    const ul = $('sources-credits');
    for (const a of meta.credits_fr) { const li = document.createElement('li'); li.textContent = a; ul.append(li); }
    ul.hidden = false;
  }

  // ------------------------------------------------------------ scenario player and UI

  const player = { t: 0, playing: false, speed: SPEEDS[1], started: false };
  const playBtn = $('btn-play');
  const seek = $('seek');
  const speedBtn = $('btn-speed');
  const rows = [];

  function drawSpark(row) {
    const cv = row.canvas;
    const r = cv.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 3);
    cv.width = Math.max(1, Math.round(r.width * dpr));
    cv.height = Math.max(1, Math.round(r.height * dpr));
    const ctx = cv.getContext('2d');
    ctx.scale(dpr, dpr);
    const w = r.width, h = r.height;
    const vals = row.gauge.values;
    const max = Math.max(...vals, 1e-9) * 1.08;
    const x = (i) => (i / (vals.length - 1)) * w;
    const y = (v) => h - 2 - (v / max) * (h - 5);
    ctx.beginPath();
    ctx.moveTo(0, h);
    vals.forEach((v, i) => ctx.lineTo(x(i), y(v)));
    ctx.lineTo(w, h);
    ctx.closePath();
    ctx.fillStyle = `${row.color}22`;
    ctx.fill();
    ctx.beginPath();
    vals.forEach((v, i) => (i ? ctx.lineTo(x(i), y(v)) : ctx.moveTo(x(i), y(v))));
    ctx.strokeStyle = row.color;
    ctx.lineWidth = 2;
    ctx.lineJoin = 'round';
    ctx.stroke();
    ctx.strokeStyle = 'rgba(30,35,40,0.2)';
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(0, h - 0.5); ctx.lineTo(w, h - 0.5); ctx.stroke();
  }
  function seekFromPointer(e, el) {
    const r = el.getBoundingClientRect();
    setTime(clamp((e.clientX - r.left) / r.width, 0, 1) * duration, true);
  }

  if (scen) {
    seek.max = String(duration);
    for (const cfg of CHART_ROWS) {
      const gauge = gaugeById.get(cfg.id);
      if (!gauge) continue;
      const rowEl = document.createElement('div');
      rowEl.className = 'row';
      rowEl.innerHTML = '<div class="name"></div><div class="spark"><canvas></canvas><div class="head"></div></div><div class="val"></div>';
      rowEl.querySelector('.name').textContent = gauge.label_fr;
      $('chart-rows').append(rowEl);
      const spark = rowEl.querySelector('.spark');
      const row = { cfg, gauge, color: cfg.color, canvas: rowEl.querySelector('canvas'), head: rowEl.querySelector('.head'), val: rowEl.querySelector('.val'), last: '' };
      spark.addEventListener('pointerdown', (e) => { spark.setPointerCapture(e.pointerId); seekFromPointer(e, spark); spark.dataset.drag = '1'; });
      spark.addEventListener('pointermove', (e) => { if (spark.dataset.drag === '1') seekFromPointer(e, spark); });
      spark.addEventListener('pointerup', () => { spark.dataset.drag = '0'; });
      spark.addEventListener('pointercancel', () => { spark.dataset.drag = '0'; });
      rows.push(row);
    }
    // Event ticks on the timeline.
    events.forEach((ev, i) => {
      const b = document.createElement('span');
      b.className = 'tick';
      b.style.setProperty('--f', String(ev.t / duration));
      b.dataset.index = String(i);
      $('ticks').append(b);
    });
  } else {
    $('transport').hidden = true;
    $('chart').hidden = true;
  }

  // The chart folds away on short screens (phone in landscape) so the 3D view keeps room.
  const chartEl = $('chart');
  function setChartCollapsed(collapsed) {
    chartEl.classList.toggle('is-collapsed', collapsed);
    $('chart-toggle').setAttribute('aria-expanded', String(!collapsed));
    requestAnimationFrame(() => { measureUi(); rows.forEach(drawSpark); requestRender(); });
  }
  $('chart-toggle').addEventListener('click', () => setChartCollapsed(!chartEl.classList.contains('is-collapsed')));
  if (innerHeight < 520) chartEl.classList.add('is-collapsed');

  let snapPending = true;
  let uiT = -1;
  function setTime(t, snap = true) {
    player.t = clamp(t, 0, duration);
    if (snap) snapPending = true;
    requestRender();
  }
  function play() {
    if (!scen) return;
    if (player.t >= duration - 1) setTime(0, true);
    player.playing = true;
    player.started = true;
    playBtn.classList.add('is-playing');
    playBtn.classList.remove('is-invite');
    playBtn.setAttribute('aria-label', 'Pause');
    hideHint();
    requestRender();
  }
  function pause() {
    player.playing = false;
    playBtn.classList.remove('is-playing');
    playBtn.setAttribute('aria-label', 'Lecture');
    requestRender();
  }
  playBtn.addEventListener('click', () => (player.playing ? pause() : play()));
  playBtn.classList.add('is-invite');
  speedBtn.addEventListener('click', () => {
    player.speed = SPEEDS[(SPEEDS.indexOf(player.speed) + 1) % SPEEDS.length];
    speedBtn.textContent = `×${player.speed}`;
  });
  speedBtn.textContent = `×${player.speed}`;
  seek.addEventListener('input', () => setTime(Number(seek.value), true));
  seek.addEventListener('pointerdown', hideHint);

  function captionAt(t) {
    let last = null;
    for (const ev of events) if (ev.t <= t) last = ev;
    if (t >= duration - 1 && duration > 0) return 'Fin de la simulation';
    if (!last) return 'Marche normale : azote + hydrogène → ammoniac';
    return last.label_fr;
  }
  let lastCaption = '';
  function updateScenarioUi(t) {
    const cap = captionAt(t);
    if (cap !== lastCaption) { lastCaption = cap; $('topcard-line').textContent = cap; }
    const clk = clockText(t);
    if ($('clock').textContent !== clk) $('clock').textContent = clk;
    if (Number(seek.value) !== Math.round(t)) seek.value = String(Math.round(t));
    const ticks = $('ticks').children;
    let lastPassed = -1;
    events.forEach((ev, i) => { if (ev.t <= t) lastPassed = i; });
    for (let i = 0; i < ticks.length; i++) {
      ticks[i].classList.toggle('is-passed', i <= lastPassed);
      ticks[i].classList.toggle('is-last', i === lastPassed);
    }
    for (const r of rows) {
      const v = series(r.gauge.values, t);
      const text = `${fmt(v, r.cfg.dec)}<small>${NBSP}${r.gauge.unit}</small>`;
      if (text !== r.last) { r.last = text; r.val.innerHTML = text; }
      r.head.style.left = `${(t / duration) * 100}%`;
    }
  }

  // Scenario title: from scenario.json if present.
  if (scen && scen.meta && scen.meta.title_fr) $('topcard-title').textContent = scen.meta.title_fr;

  let simTime = 0; // real seconds, drives effects
  function updateScenario(dt) {
    const snap = snapPending;
    snapPending = false;
    let moving = false;
    const simDt = player.playing ? dt * player.speed : 0; // fronts only travel while the simulation runs
    for (const p of pipes) { updatePipe(p, player.t, simDt, snap); if (p.moving) moving = true; }
    fogActivity = backupPipe ? clamp(backupPipe.ratio, 0, 1) : 0;
    updateFlames(player.t, simTime);
    updateLabelStates(player.t);
    updateScenarioUi(player.t);
    return moving;
  }

  // ------------------------------------------------------------ render loop (on demand)

  let needsRender = true;
  let renderCount = 0;
  function requestRender() { needsRender = true; }
  const lastPos = new THREE.Vector3(NaN, 0, 0);
  const lastQuat = new THREE.Quaternion();
  let lastNow = performance.now();
  let lastRenderAt = 0;
  let lastFicheAt = 0;
  let slowFrames = 0;
  let pipesMoving = false;

  function frame(now) {
    requestAnimationFrame(frame);
    const dt = Math.min(0.1, (now - lastNow) / 1000);
    lastNow = now;
    let dirty = needsRender;
    needsRender = false;

    if (updateTween(dt)) dirty = true;
    if (controls.update()) dirty = true;
    enforceLimits();
    if (updateViewOffset(dt)) dirty = true;

    if (player.playing) {
      player.t += dt * player.speed;
      if (player.t >= duration) { player.t = duration; pause(); }
      dirty = true;
    }
    if (player.playing || snapPending || uiT !== player.t) {
      pipesMoving = updateScenario(dt);
      uiT = player.t;
      dirty = true;
    }
    if (!lastPos.equals(camera.position) || !lastQuat.equals(camera.quaternion)) {
      lastPos.copy(camera.position);
      lastQuat.copy(camera.quaternion);
      dirty = true;
    }
    // Ambient animation (plume, flame flicker): about 20 images per second when nothing else moves.
    const ambient = !REDUCED_MOTION && (plumeSystems.length > 0 || flameActive || (fogSystems.length > 0 && fogActivity > 0.01));
    if (!dirty && ambient && now - lastRenderAt > 48) dirty = true;
    if (selected && !REDUCED_MOTION && !dirty && now - lastRenderAt > 48) dirty = true; // footprint pulse
    if (!dirty) return;

    const t1 = performance.now();
    const effectDt = Math.min(0.1, (now - lastRenderAt) / 1000) || dt;
    lastRenderAt = now;
    if (!REDUCED_MOTION) simTime += effectDt;
    updatePuffs(effectDt);
    if (flameActive) updateFlames(player.t, simTime);
    if (selected) footprintMaterial.opacity = REDUCED_MOTION ? 0.5 : 0.42 + 0.14 * Math.sin(simTime * 3);
    if (selected && now - lastFicheAt > 200) { lastFicheAt = now; refreshFiche(false); }
    camera.updateMatrixWorld();
    updateShadowFit();
    layoutLabels();
    puffScale();
    renderCount++;
    renderer.render(scene, camera);
    labelRenderer.render(scene, camera);

    // Lower the pixel ratio if the device cannot keep up.
    const cost = performance.now() - t1;
    if (cost > 30 && pixelRatio > 1) {
      if (++slowFrames > 20) { slowFrames = 0; pixelRatio = Math.max(1, pixelRatio - 0.25); renderer.setPixelRatio(pixelRatio); renderer.setSize(innerWidth, innerHeight); }
    } else slowFrames = Math.max(0, slowFrames - 1);
  }

  // ------------------------------------------------------------ resize

  let resizeTimer = 0;
  function onResize() {
    renderer.setPixelRatio(pixelRatio);
    renderer.setSize(innerWidth, innerHeight);
    labelRenderer.setSize(innerWidth, innerHeight);
    camera.aspect = innerWidth / innerHeight;
    camera.updateProjectionMatrix();
    applyViewOffset();
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      measureUi();
      setViewOffsetTarget();
      for (const r of rows) drawSpark(r);
      if (!interacted && !selected) flyHome(0);
      requestRender();
    }, 120);
    requestRender();
  }
  addEventListener('resize', onResize);
  addEventListener('orientationchange', onResize);

  // ------------------------------------------------------------ first frame

  $('hud').hidden = false;
  camera.aspect = innerWidth / innerHeight;
  camera.updateProjectionMatrix();
  const startT = PARAMS.has('t') ? Number(PARAMS.get('t')) : 0;
  if (scen) { player.t = clamp(startT, 0, duration); }
  measureUi();
  flyHome(0);
  updateScenario(0);
  rows.forEach(drawSpark);
  measureUi();
  puffScale();
  camera.updateMatrixWorld();
  updateShadowFit();
  renderer.compile(scene, camera);
  setProgress(1);
  requestRender();
  lastRenderAt = performance.now();
  requestAnimationFrame(frame);

  await new Promise((r) => setTimeout(r, 120));
  loaderEl.classList.add('is-done');
  loaderEl.addEventListener('transitionend', () => loaderEl.remove(), { once: true });
  setTimeout(() => loaderEl.remove(), 900);
  setTimeout(() => { measureUi(); showHint(); }, 700);
  if (PARAMS.has('speed')) { player.speed = Number(PARAMS.get('speed')) || player.speed; speedBtn.textContent = `×${player.speed}`; }
  if (PARAMS.get('autoplay') === '1') play();
  const loadMs = Math.round(performance.now());

  // Small, harmless handle for automated checks (no visual effect).
  window.__plant = {
    camera, controls, scene, meta, scen, pipes, labels, renderer,
    loadMs, moduleMs: Math.round(performance.now() - t0),
    get t() { return player.t; },
    get playing() { return player.playing; },
    get selected() { return selected; },
    get renderCount() { return renderCount; },
    get flames() { return flames.map((f) => ({ node: f.node, level: f.level, visible: f.mesh.visible })); },
    get fogActivity() { return fogActivity; },
    get moving() { return (player.playing && pipesMoving) || Boolean(tween); },
    setTime, play, pause, select, closeFiche, flyHome, render: requestRender,
    setSpeed: (s) => { player.speed = s; speedBtn.textContent = `×${s}`; },
    visibleLabels: () => labels.filter((l) => l.shown).map((l) => l.nid),
    pointFor: (nid) => { const b = new THREE.Box3().setFromObject(byName.get(nodes[nid].objects[0])); const p = b.getCenter(new THREE.Vector3()); p.project(camera); return { x: (p.x * 0.5 + 0.5) * innerWidth, y: (-p.y * 0.5 + 0.5) * innerHeight }; },
  };
}

main().catch((err) => {
  console.error(err);
  fatal('Impossible de charger la maquette 3D.');
});
