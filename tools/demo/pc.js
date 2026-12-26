/* The imaginary PC of the demonstration. Everything here is invented by one simple rule for heat:
   power goes in, heat goes out, and both take time. Nothing is read from a real PC. */

export const MINUTE = 60_000;
export const HOUR = 60 * MINUTE;
export const DAY = 24 * HOUR;
export const START = Date.now(); // when the page was opened
const ROOM = 24; // °C

/** What the PC can do: the load of the CPU and of the graphics card in percent, the part of the
    memory in use, and how much of the two loads every program takes. */
export const SCENES = {
  rest: {
    cpu: 4,
    gpu: 1,
    memory: 0.22,
    programs: { tabs: [2.1, 0.4], call: [0.4, 0], scan: [0.9, 0], music: [0.3, 0] },
  },
  tabs: {
    cpu: 23,
    gpu: 9,
    memory: 0.41,
    programs: { tabs: [15, 6], call: [4.2, 2.6], scan: [1.8, 0], music: [0.4, 0.1] },
  },
  game: {
    cpu: 46,
    gpu: 97,
    memory: 0.52,
    programs: { game: [37, 93], tabs: [4.1, 1.5], call: [2.9, 2], music: [0.4, 0] },
  },
  render: {
    cpu: 98,
    gpu: 34,
    memory: 0.66,
    programs: { render: [91, 31], tabs: [3.2, 1.4], scan: [1.6, 0], music: [0.4, 0] },
  },
  both: {
    cpu: 100,
    gpu: 100,
    memory: 0.83,
    programs: { render: [58, 27], game: [35, 71], tabs: [3.8, 1], call: [2.1, 0.8] },
  },
};

/** The programs, and their memory in megabytes. */
export const PROGRAMS = {
  game: { name: 'JustOneMoreTurn', memory: 11800 },
  render: { name: 'FinalRender_v7_really_final', memory: 14200 },
  tabs: { name: '142 browser tabs', memory: 7300 },
  call: { name: 'AMeetingThatCouldBeAnEmail', memory: 1150 },
  scan: { name: 'AntivirusHavingAThink', memory: 420 },
  music: { name: 'LoFiBeatsToOverheatTo', memory: 310 },
};

/** The PC that is shown. words is what the program itself answered for it, from tests/machines. */
export const pc = {
  id: '',
  power: null, // of the CPU and of the graphics card: at rest, at full load, °C at full load
  words: null,
  sensors: [],
  scene: 'game',
  isClean: false,
};

/* ---- numbers ---- */

export const clamp = (x, low = 0, high = 100) => Math.max(low, Math.min(high, x));
export const round = (x, digits = 1) =>
  x == null ? null : Math.round(x * 10 ** digits) / 10 ** digits;

/** A number from 0 to 1 that looks like chance and is always the same for the same moment, so that
    every period of the page tells the same story. */
export function dice(n) {
  const x = Math.sin(n * 127.1 + 11.7) * 43758.5453;
  return x - Math.floor(x);
}

/* ---- the rule for heat ---- */

let samples = []; // the last 30 days, the oldest first
let firstScene = pc.scene;

/** What the PC did in the past: an hour that is worth looking at, and before it days with evenings
    and with quiet nights. */
function sceneAt(time) {
  const back = Math.floor((START - time) / (12 * MINUTE));
  const lastHour = [firstScene, 'render', 'game', 'game', 'tabs', 'rest'];
  if (back < lastHour.length) return lastHour[back];
  const hour = new Date(time).getHours();
  const chance = dice(back);
  if (hour < 7) return chance > 0.93 ? 'render' : 'rest';
  if (hour < 17) {
    if (chance < 0.4) return 'rest';
    return chance < 0.82 ? 'tabs' : 'render';
  }
  if (chance < 0.25) return 'rest';
  if (chance < 0.5) return 'tabs';
  return chance < 0.86 ? 'game' : 'render';
}

/** Dust: the cooler of the last days gives a little less than it gave a week ago. */
function dust(time) {
  if (time >= START && pc.isClean) return 0.6;
  return time > START - 36 * HOUR ? 1 : 0.9;
}

/** The card was never cleaned in the days that the page remembers, so its past has no change. */
const dustOfCard = (time) => (time >= START && pc.isClean ? 0.75 : 1);

/** Degrees above the room for every watt, and how much warmer both make the air in the case. */
function rule(cpuPower, gpuPower) {
  const { cpu, gpu } = pc.power;
  return {
    cpu: (cpu[2] - ROOM - 6) / cpu[1],
    gpu: gpu ? (gpu[2] - ROOM - 4) / gpu[1] : 0,
    share: (cpuPower + gpuPower) / (cpu[1] + (gpu?.[1] ?? 0)),
  };
}

/** The next sample. Every part of the heat moves to its new place with a speed of its own. */
function step(before, time, seconds, scene) {
  const { cpu, gpu } = pc.power;
  const load = SCENES[scene];
  const second = Math.floor(time / 1000);
  const shake = (n) => (dice(second * 3 + n) - 0.5) * (seconds > 20 ? 4 : 9);
  const cpuLoad = clamp(load.cpu + shake(1) * Math.min(1, load.cpu / 12 + 0.2));
  const gpuLoad = clamp(load.gpu + shake(2) * Math.min(1, load.gpu / 12));
  const cpuPower = cpu[0] + (cpu[1] - cpu[0]) * (cpuLoad / 100) ** 0.72;
  const gpuPower = gpu ? gpu[0] + (gpu[1] - gpu[0]) * (gpuLoad / 100) ** 0.9 : 0;

  const heat = rule(cpuPower, gpuPower);
  const follow = (part, target, delay) =>
    before[part] + (target - before[part]) * (1 - Math.exp(-seconds / delay));
  const next = {
    time,
    scene,
    cpuLoad,
    gpuLoad,
    cpuPower,
    gpuPower,
    cpuChip: follow('cpuChip', heat.cpu * 0.45 * cpuPower, 2.2),
    cpuCooler: follow('cpuCooler', heat.cpu * 0.55 * cpuPower * dust(time), 26),
    gpuChip: follow('gpuChip', heat.gpu * 0.3 * gpuPower, 3),
    gpuCooler: follow('gpuCooler', heat.gpu * 0.7 * gpuPower * dustOfCard(time), 34),
    metal: follow('metal', 13 * heat.share, 80),
    air: follow('air', 6 * heat.share, 50),
  };
  next.cpu = ROOM + next.air + next.cpuChip + next.cpuCooler;
  next.gpu = gpu ? ROOM + next.air * 0.7 + next.gpuChip + next.gpuCooler : null;
  next.board = ROOM + 8 + next.air + next.metal;
  next.disk = ROOM + 11 + next.air + next.metal * 0.7;
  return next;
}

/** Where the heat stays at this power, after a long time. dust as in the function above. */
export function settled(cpuPower, gpuPower, dust) {
  const heat = rule(cpuPower, gpuPower);
  const air = 6 * heat.share;
  return {
    cpu: ROOM + air + heat.cpu * cpuPower * (0.45 + 0.55 * dust),
    gpu: ROOM + air * 0.7 + heat.gpu * gpuPower,
  };
}

/* ---- time ---- */

/** Invents the last 30 days, with fewer samples the older they are. */
export function begin(id, words, scene) {
  if (SCENES[scene]) pc.scene = firstScene = scene;
  Object.assign(pc, { id, words, power: words.power, sensors: movingSensors(words) });
  let last = { cpuChip: 5, cpuCooler: 8, gpuChip: 3, gpuCooler: 8, metal: 3, air: 1 };
  samples = [];
  const add = (from, to, seconds) => {
    for (let time = from; time < to; time += seconds * 1000) {
      last = step(last, time, seconds, sceneAt(time));
      samples.push(last);
    }
  };
  add(START - 30 * DAY, START - DAY, 600);
  add(START - DAY, START - HOUR, 30);
  add(START - HOUR, START, 4);
  live();
}

/** Lives through the time that passed since the last look, second after second. */
export function live() {
  const end = Date.now();
  let last = samples.at(-1);
  while (last.time + 1000 <= end) {
    const isLong = end - last.time > 5 * MINUTE; // the tab slept: only the end is lived through
    last = step(last, isLong ? end - 5 * MINUTE : last.time + 1000, 1, pc.scene);
    samples.push(last);
  }
  return last;
}

/** Where the samples of this moment begin. */
function indexOf(time) {
  let low = 0;
  let high = samples.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (samples[middle].time < time) low = middle + 1;
    else high = middle;
  }
  return low;
}

/** The samples of a period. */
export const between = (from, to) => samples.slice(indexOf(from), indexOf(to));

/* ---- sensors ---- */

/** Every sensor moves with the hottest one of its part, and keeps its own distance from it. */
function movingSensors({ sensors, heat_now: now }) {
  const partOf = ({ id, group }) => (id === 'cpu_board' ? 'cpu' : group); // it is under the CPU
  const lead = {};
  for (const sensor of sensors) {
    const part = partOf(sensor);
    const value = now[sensor.id];
    if (value == null) continue;
    lead[part] ??= value;
    if (part !== 'gpu') lead[part] = Math.max(lead[part], value);
  }
  const shakes = { cpu: 1.6, gpu: 0.9 };
  return sensors.map((sensor, number) => {
    const part = partOf(sensor);
    const value = now[sensor.id];
    return {
      id: sensor.id,
      part,
      number,
      isMissing: value == null,
      ratio: value == null ? 1 : (value - ROOM) / (lead[part] - ROOM),
      shake: shakes[sensor.group] ?? 0.3,
    };
  });
}

export function temperature(sample, { part, number, isMissing, ratio, shake }) {
  const lead = sample[part] === undefined ? sample.board : sample[part];
  if (lead == null || isMissing) return null;
  const chance = dice(Math.floor(sample.time / 4000) + number * 17) - 0.5;
  const value = ROOM + (lead - ROOM) * ratio + chance * shake;
  return round(value > 90 ? 90 + (value - 90) * 0.5 : value); // near its limit a chip slows down
}
