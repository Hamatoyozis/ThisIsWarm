/* The 3D model of the PC. It was made in Blender (model/*.py); here it only turns and glows, and it
   is drawn when something changes, not all the time. */

import { fromHex, heatColor, isDark, theme, tileStyle } from './colors.js';
import { Camera } from './model-camera.js';
import { findPlaces } from './model-places.js';
import {
  BODY_FRAGMENT,
  BODY_VERTEX,
  compile,
  FLOOR_FRAGMENT,
  FLOOR_VERTEX,
  MAX_CORES,
  MAX_SENSORS,
  MAX_SHADOWS,
} from './model-shaders.js';
import { loadShape } from './model-shape.js';
import { choice, coreLabel, isCore, pick, sensorOf, sensors, state, valueOf } from './state.js';
import { $, clamp, el, recall, remember, toggle } from './tools.js';
import { degrees, num, tr } from './words.js';

/** How far the glow of a place goes, in centimetres. model/kit.py has the same numbers. */
const REACH = {
  vrm: 3.4,
  pch: 2.6,
  pcie: 2.2,
  gpu: 5.5,
  gpu_mem: 3,
  gpu_hot: 3,
  gpu2: 5.5,
  gpu2_mem: 3,
  gpu2_hot: 3,
  sata: 5,
  satab: 5,
  m2: 2.4,
  m2b: 2.4,
  nvme1: 1.4,
  nvme2: 1.3,
  pkg: 0,
  cpu_board: 2.4,
};
const SCANNER = 1100; // milliseconds from the normal view to the thermal one
const FLIGHT = 550; // milliseconds from one view to another

/** Until a model is loaded, and in a browser that cannot show one, these do nothing. */
export const model = { name: null, update() {}, draw() {}, recolor() {} };

/** Loads the model of this PC, once. */
export async function loadModel() {
  if (model.name) return;
  model.name = state.current.pc?.picture ?? 'desktop';
  try {
    await buildModel($('gl'), model.name);
  } catch (error) {
    console.warn(error);
    turnOff();
    $('gl').hidden = true;
    const text = tr(
      'The 3D model could not be loaded in this browser. Every number is in the list and in the heat map.',
    );
    const style = 'padding:40px 0';
    $('stage').append(el('p', { className: 'soft', style, textContent: text }));
  }
}

function turnOff() {
  model.update = model.draw = model.recolor = () => {};
}

async function buildModel(canvas, name) {
  const gl = canvas.getContext('webgl2', { antialias: true, alpha: true });
  if (!gl) throw new Error('this browser has no WebGL2');
  const shape = await loadShape(gl, name);
  const { info } = shape;
  const body = compile(gl, BODY_VERTEX, BODY_FRAGMENT);
  const floor = makeFloor(gl);
  const useScale = makeScale(gl);
  gl.enable(gl.DEPTH_TEST);
  gl.enable(gl.CULL_FACE);
  gl.cullFace(gl.BACK);
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);

  const camera = new Camera();
  let light = {}; // what the theme says about the light: range, rim, shadow
  let pc = { parts: new Set(), places: {}, views: {} };
  let view = 'all';
  let thermal = recall('warm-thermal') !== 'off';
  let sweep = 0; // from 0, the normal view, to 1, the thermal one
  let isFirstPicture = true;
  let asked = 0;

  /** A part that this PC does not have is not drawn. */
  const isThere = (part) => {
    if (part === 0) return true;
    if (part < 10) return pc.parts.has(info.parts[part]);
    const cores = state.current?.cpu?.cores?.rows.length ?? MAX_CORES;
    return info.whole || part - 10 < cores;
  };

  function draw() {
    asked = 0;
    const [width, height] = [canvas.clientWidth, canvas.clientHeight];
    if (!width || !height) return;
    const density = Math.min(2, devicePixelRatio || 1);
    const pixels = [Math.round(width * density), Math.round(height * density)];
    if (canvas.width !== pixels[0]) canvas.width = pixels[0];
    if (canvas.height !== pixels[1]) canvas.height = pixels[1];
    camera.aim(width, height);
    gl.viewport(0, 0, ...pixels);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    const shadows = info.shadows.filter((shadow) => isThere(shadow[5]));
    floor.draw(camera.matrix, shadows.slice(0, MAX_SHADOWS), light.shadow);

    const heat = gatherHeat(info, pc.places);
    if (isFirstPicture && heat.degrees.length) {
      isFirstPicture = false;
      if (thermal) sweepTo(1);
    }
    gl.useProgram(body.program);
    const { uniforms } = body;
    gl.uniformMatrix4fv(uniforms.view, false, camera.matrix);
    gl.uniform1f(uniforms.scale, info.scale);
    gl.uniform3fv(uniforms.eye, camera.eye);
    gl.uniform3fv(uniforms.rim, light.rim);
    gl.uniform2fv(uniforms.range, light.range);
    gl.uniform1i(uniforms.board, 0);
    gl.uniform1i(uniforms.parts, 1);
    gl.uniform1i(uniforms.scaleOfHeat, 2);
    gl.uniform1f(uniforms.sweep, sweep);
    gl.uniform1f(uniforms.cold, heat.cold);
    gl.uniform1i(uniforms.count, heat.degrees.length);
    if (heat.degrees.length) {
      gl.uniform4fv(uniforms.spot, heat.spots);
      gl.uniform4fv(uniforms.glow, heat.glows);
      gl.uniform1fv(uniforms.degrees, heat.degrees);
      gl.uniform1fv(uniforms.side, heat.sides);
    }
    gl.uniform4fv(uniforms.core, heat.cores.flat());
    gl.uniform1fv(uniforms.coreDegrees, heat.coreDegrees);
    shape.draw(isThere);
    placeLabels(camera, pc.places, width, height);
  }

  model.draw = () => {
    asked ||= requestAnimationFrame(draw);
  };
  model.recolor = () => {
    light = lightOf(theme);
    useScale(light.range);
    model.draw();
  };

  /** After new readings: which parts there are, and the labels of the chosen view. */
  model.update = () => {
    const before = describe(pc);
    pc = findPlaces(info);
    if (describe(pc) !== before) {
      if (!pc.views[view]) view = 'all';
      camera.target = pc.views[view].target;
      camera.distance = pc.views[view].distance;
      drawButtons();
    }
    const labels = new Set(pc.views[view].labels);
    if (choice.sensor) labels.add(choice.sensor);
    drawLabels([...labels].filter((id) => pc.places[id]));
  };

  const calm = matchMedia('(prefers-reduced-motion: reduce)');
  /** Calls step with a number that goes from 0 to 1. */
  function animate(length, step) {
    const start = performance.now();
    const next = (time) => {
      const part = calm.matches ? 1 : clamp((time - start) / length, 0, 1);
      step(part);
      draw();
      if (part < 1) requestAnimationFrame(next);
    };
    requestAnimationFrame(next);
  }

  function sweepTo(end) {
    const start = sweep;
    animate(SCANNER, (part) => {
      const eased = part < 0.5 ? 2 * part ** 2 : 1 - 2 * (1 - part) ** 2;
      sweep = start + (end - start) * eased;
    });
  }

  function flyTo(key) {
    view = key;
    for (const button of $('m-views').querySelectorAll('[id^=v-]')) {
      button.setAttribute('aria-pressed', button.id === `v-${key}`);
    }
    model.update();
    const { target, distance, height = 0.98 } = pc.views[key];
    const from = { ...camera };
    animate(FLIGHT, (part) => {
      const eased = 1 - (1 - part) ** 3;
      const mix = (a, b) => a + (b - a) * eased;
      camera.angle = mix(from.angle, -0.3);
      camera.height = mix(from.height, height);
      camera.distance = mix(from.distance, distance);
      camera.target = target.map((x, i) => mix(from.target[i], x));
    });
  }

  function drawButtons() {
    const thermalButton = toggle(thermal, {
      className: 'do',
      id: 'm-thermal',
      textContent: tr('Thermal view'),
      onclick: () => {
        thermal = !thermal;
        isFirstPicture = false;
        thermalButton.setAttribute('aria-pressed', thermal);
        remember('warm-thermal', thermal ? 'on' : 'off');
        sweepTo(thermal ? 1 : 0);
      },
    });
    const views = Object.entries(pc.views).map(([key, { name: textContent }]) => {
      const props = { className: 'do', id: `v-${key}`, textContent, onclick: () => flyTo(key) };
      return toggle(key === view, props);
    });
    const zoomButton = (id, sign, factor, title) => {
      const onclick = () => {
        camera.zoom(factor);
        model.draw();
      };
      const props = { className: 'do', type: 'button', id, textContent: sign, title, onclick };
      return el('button', { ...props, ariaLabel: title });
    };
    const hasHeat = Object.keys(pc.places).length > 0;
    $('m-views').replaceChildren(
      ...(hasHeat ? [thermalButton, el('span', { style: 'width:10px' })] : []),
      ...(views.length > 1 ? views : []),
      zoomButton('m-in', '+', 0.8, tr('Closer')),
      zoomButton('m-out', '−', 1.25, tr('Farther')),
    );
  }

  followHand(canvas, camera);
  canvas.addEventListener('webglcontextlost', () => {
    turnOff();
    $('pins').replaceChildren();
    const text = tr('The model stopped. Loading the page again brings it back.');
    $('stage').append(el('p', { textContent: text }));
  });
  model.recolor();
  model.update();
  new ResizeObserver(() => model.draw()).observe(canvas);
  flyTo('all');
}

const describe = ({ parts, places }) => [...parts, '', ...Object.keys(places)].join();

/** Dragging turns the model, and so do the arrow keys. Ctrl and the wheel come closer. */
function followHand(canvas, camera) {
  const turn = (x, y) => {
    camera.turn(x, y);
    model.draw();
  };
  let held = null;
  canvas.addEventListener('pointerdown', ({ clientX, clientY, pointerId }) => {
    held = { x: clientX, y: clientY };
    canvas.setPointerCapture(pointerId);
  });
  canvas.addEventListener('pointermove', ({ clientX, clientY, pointerType }) => {
    if (!held) return;
    // on a touch screen, up and down belong to the page
    turn(held.x - clientX, pointerType === 'touch' ? 0 : clientY - held.y);
    held = { x: clientX, y: clientY };
  });
  for (const name of ['pointerup', 'pointercancel']) {
    canvas.addEventListener(name, () => (held = null));
  }
  canvas.addEventListener(
    'wheel',
    (event) => {
      if (!event.ctrlKey) return;
      event.preventDefault();
      camera.zoom(event.deltaY > 0 ? 1.1 : 0.9);
      model.draw();
    },
    { passive: false },
  );
  canvas.addEventListener('keydown', (event) => {
    const keys = {
      ArrowLeft: [-12, 0],
      ArrowRight: [12, 0],
      ArrowUp: [0, 12],
      ArrowDown: [0, -12],
    };
    if (!keys[event.key]) return;
    event.preventDefault();
    turn(...keys[event.key]);
  });
}

/* ---- what goes to the graphics card ---- */

/** The screen's colours are not linear, and light is added in linear ones. */
const linear = (color) => color.map((c) => (c / 255) ** 2.2);

function lightOf({ colors, heat }) {
  const [low, high] = [heat[0][0], heat.at(-1)[0]];
  const edge = linear(fromHex(colors.axis));
  const strongest = Math.max(...edge, 0.01);
  return {
    range: [low, high - low],
    rim: edge.map((c) => (c / strongest) * 0.9),
    shadow: isDark() ? 0.62 : 0.28,
  };
}

/** The colours of the theme as a small picture, for the thermal view. */
function makeScale(gl) {
  gl.activeTexture(gl.TEXTURE2);
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  for (const name of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) {
    gl.texParameteri(gl.TEXTURE_2D, name, gl.LINEAR);
  }
  for (const name of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) {
    gl.texParameteri(gl.TEXTURE_2D, name, gl.CLAMP_TO_EDGE);
  }
  return ([low, length]) => {
    const colors = Array.from({ length: 256 }, (_, i) => heatColor(low + (i / 255) * length));
    const pixels = new Uint8Array(colors.flatMap((color) => [...color, 255]));
    gl.activeTexture(gl.TEXTURE2);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 256, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
  };
}

function makeFloor(gl) {
  const { program, uniforms } = compile(gl, FLOOR_VERTEX, FLOOR_FRAGMENT);
  const square = gl.createVertexArray();
  gl.bindVertexArray(square);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  gl.enableVertexAttribArray(0);
  return {
    draw(matrix, shadows, strength) {
      gl.useProgram(program);
      gl.uniformMatrix4fv(uniforms.view, false, matrix);
      gl.uniform1f(uniforms.strength, strength);
      gl.uniform4fv(
        uniforms.box,
        shadows.flatMap((shadow) => shadow.slice(0, 4)),
      );
      gl.uniform1fv(
        uniforms.soft,
        shadows.map((shadow) => shadow[4]),
      );
      gl.uniform1i(uniforms.count, shadows.length);
      gl.enable(gl.BLEND);
      gl.depthMask(false);
      gl.bindVertexArray(square);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      gl.depthMask(true);
      gl.disable(gl.BLEND);
    },
  };
}

/** The readings of the chosen moment, in the form that the shader wants. */
function gatherHeat(info, places) {
  const coldest = theme.heat[0][0];
  const onBoard = sensors()
    .filter((s) => s.group === 'board')
    .map((s) => valueOf(s.id))
    .filter((value) => value != null);
  const cold = onBoard.length ? Math.min(...onBoard) : coldest;
  const heat = {
    cold,
    ...{ spots: [], glows: [], degrees: [], sides: [] },
    cores: Array(MAX_CORES).fill([0, 0, 0, 0]),
    coreDegrees: Array(MAX_CORES).fill(cold),
  };
  const setCore = (number, value, bright, cover) => {
    const color = linear(heatColor(value ?? coldest)).map((c) => c * bright);
    heat.cores[number] = [...color, value == null ? 0 : cover];
    heat.coreDegrees[number] = value ?? cold;
  };

  for (const [id, { point, kind, side }] of Object.entries(places)) {
    const value = valueOf(id);
    if (isCore(id)) {
      const number = +id.slice(1);
      if (number < MAX_CORES) setCore(number, value, 1.15, 1);
      continue;
    }
    if (value == null || heat.degrees.length === MAX_SENSORS) continue;
    const strength = clamp((value - 25) / 65, 0, 1);
    heat.spots.push(...point, info.reach?.[kind] ?? REACH[kind] ?? 2);
    heat.glows.push(...linear(heatColor(value)), 0.1 + 1.9 * strength ** 2);
    heat.degrees.push(value);
    heat.sides.push(side);
  }
  if (info.whole) {
    // a model with one chip: the whole of it has the temperature of the CPU
    const cpu = state.current?.cpu?.temp_max;
    const now = choice.step == null && cpu?.available ? cpu.value : null;
    setCore(0, valueOf('pkg') ?? now, 1.05, 0.85);
  }
  return heat;
}

/* ---- the labels: a button with a number, that stands on its sensor ---- */

const labels = {}; // sensor id -> its button

function drawLabels(ids) {
  for (const id in labels) {
    if (ids.includes(id)) continue;
    labels[id].remove();
    delete labels[id];
  }
  for (const id of ids) {
    const sensor = sensorOf(id);
    const value = valueOf(id);
    labels[id] ??= addLabel(id);
    const [name, number] = labels[id].firstChild.children;
    name.textContent = isCore(id) ? coreLabel(+id.slice(1)) : sensor.short;
    number.textContent = value == null ? '–' : `${num(value)}°`;
    number.style = tileStyle(value);
    const words = value == null ? tr('Not available') : degrees(value);
    labels[id].title = sensor.name;
    labels[id].setAttribute('aria-label', `${sensor.name}: ${words}`);
  }
}

function addLabel(id) {
  const inside = el('span', {}, el('i'), el('b'));
  const label = el('button', { className: 'pin', type: 'button', onclick: () => pick(id) }, inside);
  $('pins').append(label);
  return label;
}

/** Puts every label over its sensor. One that would cover another is lifted on a longer pin. */
function placeLabels(camera, places, width, height) {
  const visible = [];
  for (const [id, element] of Object.entries(labels)) {
    if (!places[id]) continue;
    const { x, y } = camera.project(places[id].point);
    element.hidden = x < 4 || x > width - 4 || y < 10 || y > height + 4;
    if (!element.hidden) visible.push({ id, element, x, y });
  }
  visible.sort((a, b) => b.y - a.y);
  const marked = (id) => (choice.sensor === id ? ' sel' : '');
  const at = ({ x, y }) => `transform:translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`;

  // a label of a core stays on its core
  const cores = visible.filter(({ id }) => isCore(id));
  const touch = (a, b) => a !== b && Math.abs(a.x - b.x) < 31 && Math.abs(a.y - b.y) < 25;
  const tight = cores.some((a) => cores.some((b) => touch(a, b))) ? ' tight' : '';
  const taken = []; // the boxes of labels that have their place: the middle, and the width
  for (const label of cores) {
    label.element.style = at(label);
    label.element.className = `pin core${marked(label.id)}${tight}`;
    taken.push({ x: label.x, y: label.y + 13, width: 32 });
  }

  for (const label of visible) {
    if (isCore(label.id)) continue;
    const box = label.element.firstChild;
    const wide = box.offsetWidth || 60;
    let lift = 20;
    for (let tries = 0; tries < 14; tries++) {
      const covered = taken.find(
        (other) =>
          Math.abs(other.x - label.x) < (other.width + wide) / 2 + 4 &&
          Math.abs(other.y - (label.y - lift)) < 30,
      );
      if (!covered) break;
      lift = label.y - covered.y + 31;
    }
    lift = clamp(Math.min(lift, label.y - 28), 12, Infinity);
    // near the side of the picture the box moves, and the pin stays
    const shift = Math.max(wide / 2 + 2 - label.x, Math.min(0, width - 2 - wide / 2 - label.x));
    const narrow = width < 520 && choice.sensor !== label.id ? ' only' : '';
    label.element.style = `${at(label)};--h:${lift.toFixed(0)}px`;
    label.element.className = `pin${marked(label.id)}${narrow}`;
    box.style.marginLeft = `${shift}px`;
    taken.push({ x: label.x + shift, y: label.y - lift, width: wide });
  }
}
