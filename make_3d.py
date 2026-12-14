"""Turn the probabilities into a rotatable 3D model, as a single HTML page.

Run main.py, matchsticks.py and heights.py first. The page is written to
docs/index.html, which GitHub Pages serves.
"""

import json
import os

PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<meta name="description" content="A rotatable 3D matchstick model of where random block buildings that stand without tipping over are most likely to have a block. Drag to turn it, zoom, and show each 1 cm cell with its probability. A button places one random building of solid blocks in the same space, coloured by whether each block falls inside the matchsticks. A menu picks an exact building height or any height, and a slider sets the probability threshold.">
<style>
/* layout: title block, then the model filling the screen, controls under it */
:root {
  --bg: #eef1f4; --ink: #1b2430; --muted: #56657a; --line: #c3ccd8;
  --panel: #ffffff; --accent: #b3261e;
  --display: "Bitter", Georgia, serif; --body: system-ui, sans-serif;
  color-scheme: light;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg: #141a22; --ink: #e8edf3; --muted: #9dabbd; --line: #38445a;
    --panel: #1f2835; --accent: #ff7a6b; color-scheme: dark;
  }
}
:root[data-theme="dark"] {
  --bg: #141a22; --ink: #e8edf3; --muted: #9dabbd; --line: #38445a;
  --panel: #1f2835; --accent: #ff7a6b; color-scheme: dark;
}
* { box-sizing: border-box; }
html, body { height: 100%; margin: 0; }
body { background: var(--bg); color: var(--ink); font: 15px/1.5 var(--body);
       display: flex; flex-direction: column; }
header, footer { padding: 14px 20px; }
h1 { font: 700 24px/1.2 var(--display); margin: 0 0 4px; text-wrap: balance; }
p { margin: 0; color: var(--muted); max-width: 65ch; }
#view { flex: 1; min-height: 240px; position: relative; }
#view canvas { position: absolute; inset: 0; touch-action: none; }
#message { padding: 20px; }
.slider { display: flex; gap: 12px; align-items: center; padding: 4px 20px 0; }
.slider input { flex: 1; min-width: 0; accent-color: var(--accent); }
.slider input:focus-visible { outline: 2px solid var(--accent); }
.slider output { min-width: 4ch; font-variant-numeric: tabular-nums; }
footer { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
button, select { font: inherit; color: var(--ink); background: var(--panel);
         border: 1px solid var(--line); border-radius: 6px;
         padding: 6px 14px; cursor: pointer; }
button[aria-pressed="true"] { border-color: var(--accent);
                              box-shadow: inset 0 -3px var(--accent); }
button:disabled { opacity: 0.5; cursor: default; }
button:focus-visible, select:focus-visible, canvas:focus-visible { outline: 2px solid var(--accent);
                                             outline-offset: -2px; }
.key { display: flex; gap: 6px; align-items: center; font-size: 13px; }
.key[hidden] { display: none; }
.key i { width: 14px; height: 14px; border-radius: 3px; margin-left: 6px; }
footer span { color: var(--muted); margin-left: auto; font-size: 13px; }
</style>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Bitter:wght@700&display=swap">
</head>
<body>
<header>
  <h1>Where a block is at least __THRESHOLD__% likely</h1>
  <p id="summary"></p>
</header>
<main id="view"></main>
<div class="slider">
  <label for="threshold">Threshold</label>
  <input id="threshold" type="range" min="1" max="100" step="1" value="__THRESHOLD__">
  <output id="percent" for="threshold">__THRESHOLD__%</output>
</div>
<footer>
  <label>Height <select id="height"><option value="">Any</option></select></label>
  <button id="random">New random building</button>
  <button id="clear" disabled>Clear building</button>
  <label>Probabilities <select id="floor"><option value="">Off</option></select></label>
  <button id="spin" aria-pressed="false">Spin</button>
  <button id="reset">Reset view</button>
  <div class="key" id="key" hidden>
    <i style="background:#2a9d8f"></i>Block inside the matchsticks
    <i style="background:#d64fae"></i>Block outside
  </div>
  <span>Drag or arrow keys to turn, scroll or pinch to zoom</span>
</footer>
<script src="https://cdn.jsdelivr.net/npm/three@0.128.0/build/three.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js"></script>
<script>
const DATA = __DATA__;
const view = document.getElementById("view");
const slider = document.getElementById("threshold");
const heightMenu = document.getElementById("height");
for (const set of Object.values(DATA.sets)) {
  set.cells = set.cells.map(([x, y, z, p]) => ({ at: [x, y, z], p }));
}
let height = 0;           // chosen height in cm; 0 means any
let data = DATA.sets.any; // probabilities for that height

// same rules as random_positions() in main.py; z is up
function randomPositions(count) {
  const directions = [[-1, 0, 0], [1, 0, 0], [0, -1, 0], [0, 1, 0],
                      [0, 0, -1], [0, 0, 1]];
  const pick = list => list[Math.floor(Math.random() * list.length)];
  const positions = [[0, 0, 0]];
  const taken = new Set(["0,0,0"]);
  while (positions.length < count) {
    const from = pick(positions), step = pick(directions);
    const next = from.map((v, i) => v + step[i]);
    if (next[2] >= 0 && !taken.has(String(next))) {
      positions.push(next);
      taken.add(String(next));
    }
  }
  return positions;
}

const heightOf = positions => Math.max(...positions.map(p => p[2])) + 1;
const cellsAt = percent => data.cells.filter(c => c.p >= percent / 100);

// same as height_plan() and grow_to_height() in main.py
function heightPlan(count, height) {
  const plan = Array.from({ length: count + 1 }, () => new Array(height).fill(0));
  plan[count][0] = 1;
  for (let n = count - 1; n > 0; n--) {
    plan[n][0] = 1;
    for (let r = 1; r < height; r++) {
      plan[n][r] = plan[n + 1][r] + plan[n + 1][r - 1] / (n + 3);
    }
  }
  return plan;
}

// cells are packed into one number: x + row * y + layer * z
function growToHeight(count, height, plan) {
  const row = 2 * count + 1, layer = row * row, ground = -Math.floor(layer / 2);
  const steps = [-1, 1, -row, row, -layer, layer];
  const cells = [0], taken = new Set(cells);
  let top = [0], level = 0, free = 5, rises = height - 1, weight = 1;
  for (let n = 1; n < count; n++) {
    let up = 0, next;
    if (rises) {
      const stay = plan[n + 1][rises];
      const rise = top.length / (free - top.length) * plan[n + 1][rises - 1];
      up = stay ? rise / (rise + stay) : 1;
    }
    if (up && Math.random() < up) {
      next = top[Math.floor(Math.random() * top.length)] + layer;
      weight *= top.length / free / up;
      top = [next];
      level++;
      rises--;
    } else {
      weight *= (free - top.length) / free / (1 - up);
      const limit = ground + (level + 1) * layer;  // first cell above the top
      do {
        const side = Math.floor(Math.random() * 6 * n);
        next = cells[Math.floor(side / 6)] + steps[side % 6];
      } while (next < ground || next >= limit || taken.has(next));
      if (next >= limit - layer) top.push(next);
    }
    const touching = steps.filter(step => taken.has(next + step)).length;
    free += 6 - 2 * touching - (next < ground + layer ? 1 : 0);
    cells.push(next);
    taken.add(next);
  }
  return { cells, weight };
}

// same rule as stands() in main.py: is the centre of mass strictly inside the
// area the ground blocks cover? Whole numbers only, so exact balance is exact.
function stands(positions) {
  const n = positions.length;
  const centre = [0, 1].map(  // 2n times the centre of mass
    axis => positions.reduce((sum, p) => sum + 2 * p[axis] + 1, 0));
  const corners = new Map();
  for (const [x, y, z] of positions) {
    if (z !== 0) continue;
    for (const [dx, dy] of [[0, 0], [1, 0], [1, 1], [0, 1]]) {
      const corner = [2 * n * (x + dx), 2 * n * (y + dy)];
      corners.set(String(corner), corner);
    }
  }
  const points = [...corners.values()].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const turn = (a, b, p) =>
    (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]);
  const half = list => {
    const chain = [];
    for (const p of list) {
      while (chain.length >= 2 &&
             turn(chain[chain.length - 2], chain[chain.length - 1], p) <= 0) {
        chain.pop();
      }
      chain.push(p);
    }
    return chain.slice(0, -1);
  };
  const hull = [...half(points), ...half([...points].reverse())];
  return hull.every((a, i) => turn(a, hull[(i + 1) % hull.length], centre) > 0);
}

// a random building that stands, exactly `height` high (0 means any height)
function standingBuilding(count, height) {
  for (let tries = 0; !height || tries < 2000; tries++) {
    const positions = randomPositions(count);
    if ((!height || heightOf(positions) === height) && stands(positions)) {
      return positions;
    }
  }
  // too rare to wait for: draw from weighted buildings grown straight to it
  const plan = heightPlan(count, height);
  const grown = Array.from({ length: 20000 },
                           () => growToHeight(count, height, plan));
  const row = 2 * count + 1, layer = row * row;
  const unpack = cell => {
    const z = Math.floor((cell + Math.floor(layer / 2)) / layer);
    const rest = cell + Math.floor(layer / 2) - z * layer;
    return [rest % row - count, Math.floor(rest / row) - count, z];
  };
  let total = grown.reduce((sum, g) => sum + g.weight, 0);
  while (total > 0) {  // draw by weight until one of them stands
    let left = Math.random() * total;
    const chosen = grown.find(g => g.weight && (left -= g.weight) <= 0);
    if (!chosen) break;  // only rounding left over
    const positions = chosen.cells.map(unpack);
    if (stands(positions)) return positions;
    total -= chosen.weight;
    chosen.weight = 0;
  }
  return standingBuilding(count, height);
}

// how common a height is among all buildings
function shareText(share) {
  const short = (value, more) =>
    value.toLocaleString("en", { maximumSignificantDigits: 2, ...more });
  if (share >= 0.001) return `${short(100 * share)}% of buildings`;
  const power = String(Math.round(-Math.log10(share)));
  const many = share < 1e-15
    ? "10" + power.replace(/\d/g, d => "⁰¹²³⁴⁵⁶⁷⁸⁹"[d])
    : short(1 / share, share < 1e-6
        ? { notation: "compact", compactDisplay: "long" } : {});
  return `1 in ${many} buildings`;
}

// same rule as matchsticks.py: outline every side that has no cell next to it
function outlineSticks(positions) {
  const taken = new Set(positions.map(String));
  const sticks = new Map();
  for (const at of positions) {
    for (let axis = 0; axis < 3; axis++) {
      for (const sign of [-1, 1]) {
        const next = [...at];
        next[axis] += sign;
        if (taken.has(String(next))) continue;
        const [u, v] = [0, 1, 2].filter(i => i !== axis);
        const corners = [[0, 0], [1, 0], [1, 1], [0, 1]].map(([du, dv]) => {
          const corner = [...at];
          if (sign > 0) corner[axis] += 1;
          corner[u] += du;
          corner[v] += dv;
          return corner;
        });
        corners.forEach((a, i) => {
          const ends = [a, corners[(i + 1) % 4]].sort(
            (p, q) => p[0] - q[0] || p[1] - q[1] || p[2] - q[2]);
          sticks.set(String(ends), ends);
        });
      }
    }
  }
  return [...sticks.values()];
}

function start() {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  view.appendChild(renderer.domElement);
  renderer.domElement.tabIndex = 0;
  renderer.domElement.setAttribute("aria-label", "3D matchstick model");

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(28, 1, 0.1, 300);
  const controls = new THREE.OrbitControls(camera, renderer.domElement);
  controls.enablePan = false;
  controls.minDistance = 4;
  controls.maxDistance = 120;
  scene.add(new THREE.HemisphereLight(0xffffff, 0x667085, 0.85));
  const sun = new THREE.DirectionalLight(0xffffff, 0.45);
  sun.position.set(3, 8, 6);
  scene.add(sun);

  // data has z up, three.js has y up
  const toScene = ([x, y, z]) => new THREE.Vector3(x, z, -y);
  function extentOf(positions) {
    const box = new THREE.Box3();
    for (const at of positions) {
      box.expandByPoint(toScene(at));
      box.expandByPoint(toScene(at.map(v => v + 1)));
    }
    return box;
  }

  const outline = new THREE.Group();   // matchsticks
  const labels = new THREE.Group();    // probabilities of one floor
  const building = new THREE.Group();  // solid random building
  scene.add(outline, labels, building);

  const wood = new THREE.MeshLambertMaterial({ color: 0xd6a55c });
  const red = new THREE.MeshLambertMaterial({ color: 0xb3261e });
  const shaft = new THREE.BoxGeometry(0.07, 0.9, 0.07);
  const head = new THREE.SphereGeometry(0.065, 16, 12);
  const up = new THREE.Vector3(0, 1, 0);
  function drawSticks(sticks) {
    outline.clear();
    sticks.forEach(([a, b], i) => {
      let from = toScene(a), to = toScene(b);
      if (i % 2) [from, to] = [to, from];  // spread the heads around
      const along = to.clone().sub(from).normalize();
      const match = new THREE.Group();
      const stick = new THREE.Mesh(shaft, wood);
      const tip = new THREE.Mesh(head, red);
      tip.position.y = 0.41;
      tip.scale.y = 1.6;
      match.add(stick, tip);
      match.position.copy(from).add(to).multiplyScalar(0.5);
      match.quaternion.setFromUnitVectors(up, along);
      outline.add(match);
    });
  }

  const textures = new Map();  // one label image per percentage
  function label(text) {
    if (!textures.has(text)) {
      const canvas = document.createElement("canvas");
      canvas.width = 160; canvas.height = 80;
      const g = canvas.getContext("2d");
      g.fillStyle = "rgba(27,36,48,0.9)";
      g.fillRect(8, 12, 144, 56);
      g.fillStyle = "#fff";
      g.font = "bold 38px system-ui, sans-serif";
      g.textAlign = "center"; g.textBaseline = "middle";
      g.fillText(text, 80, 42);
      textures.set(text, new THREE.SpriteMaterial(
        { map: new THREE.CanvasTexture(canvas), depthTest: false }));
    }
    const sprite = new THREE.Sprite(textures.get(text));
    sprite.scale.set(0.56, 0.28, 1);
    return sprite;
  }

  const cube = new THREE.BoxGeometry(0.94, 0.94, 0.94);
  const glass = new THREE.MeshBasicMaterial(
    { color: 0x4a7fd0, transparent: true, opacity: 0.14, depthWrite: false });
  const solid = new THREE.BoxGeometry(0.9, 0.9, 0.9);
  const hit = new THREE.MeshLambertMaterial({ color: 0x2a9d8f });
  const miss = new THREE.MeshLambertMaterial({ color: 0xd64fae });

  const floor = document.getElementById("floor");
  const title = document.querySelector("h1");
  const summary = document.getElementById("summary");
  const clearButton = document.getElementById("clear");
  let inside = [], likely = new Set(), expected = 0, stickCount = 0;
  let current = null;  // positions of the building on screen
  const built = [];    // every building so far

  // one floor at a time, so the labels stay readable
  function drawLabels() {
    labels.clear();
    if (floor.value === "") return;
    for (const { at, p } of inside) {
      if (at[2] !== Number(floor.value)) continue;
      const center = toScene(at.map(v => v + 0.5));
      const block = new THREE.Mesh(cube, glass);
      const text = label(Math.round(p * 100) + "%");
      block.position.copy(center);
      text.position.copy(center);
      labels.add(block, text);
    }
  }

  const countInside = positions =>
    positions.filter(at => likely.has(String(at))).length;
  const cellWord = n => n === 1 ? "cell" : "cells";

  function describe() {
    title.textContent = `Where a block is at least ${slider.value}% likely`;
    if (!current) {
      summary.textContent =
        `${stickCount} matchsticks around ${inside.length} ` +
        `${cellWord(inside.length)} of 1 cm, from ${DATA.blocks}-block buildings ` +
        "that stand without tipping over, " +
        (height ? `${height} cm high (${shareText(data.share)}).`
                : "of any height.") +
        ` On average ${expected.toFixed(1)} of a building's blocks land inside.`;
      return;
    }
    const hits = countInside(current);
    const average =
      built.reduce((sum, p) => sum + countInside(p), 0) / built.length;
    summary.textContent =
      `Random standing building, ${heightOf(current)} cm high: ${hits} of ${DATA.blocks} ` +
      `blocks are inside the ${slider.value}% matchsticks, filling ${hits} of ` +
      `their ${inside.length} ${cellWord(inside.length)}. Expected: ` +
      `${expected.toFixed(1)} blocks. Average of ${built.length} so far: ` +
      `${average.toFixed(1)}.`;
  }

  function paint() {  // teal inside the matchsticks, pink outside
    for (const block of building.children) {
      block.material = likely.has(block.userData.key) ? hit : miss;
    }
  }

  function setThreshold() {
    document.getElementById("percent").textContent = slider.value + "%";
    inside = cellsAt(Number(slider.value));
    likely = new Set(inside.map(c => String(c.at)));
    expected = inside.reduce((sum, c) => sum + c.p, 0);
    const sticks = outlineSticks(inside.map(c => c.at));
    stickCount = sticks.length;
    drawSticks(sticks);

    const chosen = floor.value;
    floor.length = 1;  // keep only "Off"
    for (const z of [...new Set(inside.map(c => c.at[2]))].sort((a, b) => a - b)) {
      floor.add(new Option(`Floor ${z + 1} (z = ${z})`, z));
    }
    floor.value = chosen;
    if (floor.selectedIndex < 0) floor.value = "";
    drawLabels();
    paint();
    describe();
  }

  // the grid is sized for the widest outline, so it stays put while sliding
  let grid;
  function drawGrid() {
    const color = getComputedStyle(document.documentElement)
      .getPropertyValue("--line").trim();
    if (grid) scene.remove(grid);
    const box = extentOf(data.cells.map(c => c.at));
    if (current) box.union(extentOf(current));
    const size = box.getSize(new THREE.Vector3());
    const centre = box.getCenter(new THREE.Vector3());
    const span = Math.max(size.x, size.z) + 2;
    grid = new THREE.GridHelper(span, span, color, color);
    // keep the lines on whole centimetres
    const snap = v => Math.round(v - span / 2) + span / 2;
    grid.position.set(snap(centre.x), -0.07, snap(centre.z));
    scene.add(grid);
  }

  let middle = new THREE.Vector3();
  function place(turn, tilt, distance) {
    camera.position.set(Math.sin(turn) * Math.cos(tilt), Math.sin(tilt),
      Math.cos(turn) * Math.cos(tilt)).multiplyScalar(distance).add(middle);
    controls.target.copy(middle);
    controls.update();
  }
  function fit() {  // centre on the outline and building; returns the distance
    const box = extentOf(inside.map(c => c.at));
    if (current) box.union(extentOf(current));
    middle = box.getCenter(new THREE.Vector3());
    const radius = box.getSize(new THREE.Vector3()).length() / 2;
    const half = THREE.MathUtils.degToRad(camera.fov) / 2;
    const narrow = Math.min(half, Math.atan(Math.tan(half) * camera.aspect));
    return radius / Math.sin(narrow);
  }
  function reset() {
    const distance = fit();
    place(0.44, 0.42, distance);
  }
  function refit() {  // for a new size, keeping the viewing angle
    const direction = camera.position.clone().sub(controls.target).normalize();
    const distance = fit();
    camera.position.copy(direction.multiplyScalar(distance).add(middle));
    controls.target.copy(middle);
    controls.update();
  }

  function showBuilding(positions) {
    current = positions;
    building.clear();
    for (const at of positions || []) {
      const block = new THREE.Mesh(solid, hit);
      block.userData.key = String(at);
      block.position.copy(toScene(at.map(v => v + 0.5)));
      building.add(block);
    }
    paint();
    describe();
    clearButton.disabled = !positions;
    document.getElementById("key").hidden = !positions;
    drawGrid();  // the camera is left alone, so spin, angle and zoom carry on
  }

  slider.value = DATA.threshold;
  setThreshold();
  drawGrid();
  slider.addEventListener("input", setThreshold);
  floor.addEventListener("change", drawLabels);
  for (const [key, set] of Object.entries(DATA.sets)) {
    if (key !== "any") {
      heightMenu.add(new Option(`${key} cm: ${shareText(set.share)}`, key));
    }
  }
  heightMenu.value = "";
  heightMenu.addEventListener("change", () => {
    height = Number(heightMenu.value);
    data = DATA.sets[heightMenu.value || "any"];
    built.length = 0;  // the average only makes sense for one height
    current = null;
    building.clear();
    setThreshold();
    showBuilding(null);
    refit();
  });
  document.getElementById("random").addEventListener("click", () => {
    const positions = standingBuilding(DATA.blocks, height);
    built.push(positions);
    showBuilding(positions);
  });
  clearButton.addEventListener("click", () => showBuilding(null));

  new MutationObserver(drawGrid).observe(document.documentElement,
    { attributes: true, attributeFilter: ["data-theme"] });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", drawGrid);

  let fitted = false;
  new ResizeObserver(() => {
    const { clientWidth: w, clientHeight: h } = view;
    if (!w || !h) return;
    renderer.setSize(w, h);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    if (!fitted) { reset(); fitted = true; }
  }).observe(view);

  const spin = document.getElementById("spin");
  spin.addEventListener("click", () => {
    controls.autoRotate = !controls.autoRotate;
    spin.setAttribute("aria-pressed", controls.autoRotate);
  });
  document.getElementById("reset").addEventListener("click", reset);

  renderer.domElement.addEventListener("keydown", event => {
    const offset = camera.position.clone().sub(middle);
    const s = new THREE.Spherical().setFromVector3(offset);
    const step = { ArrowLeft: [-0.15, 0], ArrowRight: [0.15, 0],
                   ArrowUp: [0, -0.1], ArrowDown: [0, 0.1] }[event.key];
    if (!step) return;
    event.preventDefault();
    s.theta += step[0];
    s.phi += step[1];
    s.makeSafe();
    camera.position.setFromSpherical(s).add(middle);
  });

  renderer.setAnimationLoop(() => {
    controls.update();
    renderer.render(scene, camera);
  });
}

try {
  start();
} catch (error) {
  console.error(error);
  view.innerHTML = '<p id="message">The 3D view could not start. It needs ' +
    'WebGL and a connection to load the drawing library.</p>';
}
</script>
</body>
</html>
"""


def load(path):
    with open(path) as file:
        return json.load(file)


def page_set(share, rows):
    """What the page needs for one height; 0.01 is the slider's lowest value."""
    return {"share": share,
            "cells": [[x, y, z, p] for x, y, z, p in rows if p >= 0.01]}


def main():
    model = load("matchsticks.json")
    mixed = load("probabilities.json")
    by_height = load("probabilities_by_height.json")
    blocks = mixed["blocks_per_building"]
    if mixed["height"] is not None or by_height["blocks_per_building"] != blocks:
        raise SystemExit("probabilities.json must be for any height, with the "
                         "same number of blocks as probabilities_by_height.json")

    sets = {"any": page_set(1.0, sorted(
        [c["x"], c["y"], c["z"], c["probability"]] for c in mixed["coordinates"]))}
    for height, entry in by_height["heights"].items():
        sets[height] = page_set(entry["share"], entry["coordinates"])
    data = {"sets": sets, "threshold": model["threshold_percent"],
            "blocks": blocks}

    page = (PAGE.replace("__TITLE__", f"Matchstick model of {blocks}-block buildings")
            .replace("__THRESHOLD__", f"{model['threshold_percent']:g}")
            .replace("__DATA__", json.dumps(data, separators=(",", ":"))))
    os.makedirs("docs", exist_ok=True)
    with open("docs/index.html", "w") as file:
        file.write(page)
    print(f"Saved docs/index.html: {len(sets)} height choices, "
          f"{len(page)} bytes")


if __name__ == "__main__":
    main()
