/* What the page knows, and what was chosen on it. Every part draws from here. */

import { firstLook } from './api.js';
import { theme } from './colors.js';
import { recall, remember } from './tools.js';

/** The last answers of the monitor. */
export const state = {
  look: firstLook,
  current: null, // the last reading of everything
  temperatures: {}, // sensor id -> its temperature now
  board: null, // the full answer: also findings, programs, protections...
  heat: null, // every heat sensor over the chosen period
  steps: [], // the time of every step in state.heat
  history: null, // power and load over the chosen period
  measuring: [], // measurements that run now
  leaders: null, // who used the most in the last minute
  closing: null, // the program that is being closed
  trail: [], // the temperatures of the last minutes: {ts, values}
  failures: 0, // how many times in a row the monitor did not answer
};

/** What the parts of the page may ask for without knowing how it is done. main.js fills it in. */
export const page = {
  async load() {}, // read everything again
  draw() {}, // draw everything again, with other colours
  busyChanged() {}, // an action started or ended
};

export const cards = () => state.current?.gpus ?? [];
export const coreLabel = (number) => state.current?.cpu?.cores?.rows[number]?.label ?? number;
export const isCore = (id) => /^c\d+$/.test(id);

/* ---- the heat sensors ---- */

export const sensors = () => state.heat?.sensors ?? [];
export const sensorOf = (id) => sensors().find((s) => s.id === id);

/** The middle of every step, in milliseconds. */
export function stepTimes({ end, series }) {
  if (series.start == null) return [];
  const count = Math.ceil((end - series.start) / series.step_ms);
  return Array.from({ length: count }, (_, i) => series.start + (i + 0.5) * series.step_ms);
}

/** The value in a step. A sensor stored once a minute still has one between two readings. */
export function valueInStep(values, step) {
  const { step_ms } = state.heat.series;
  for (let i = step; values && i >= 0 && (step - i) * step_ms <= Math.max(step_ms, 90000); i--) {
    if (values[i] != null) return values[i];
  }
  return null;
}

/** The temperature of a sensor at the chosen moment. */
export const valueOf = (id) =>
  choice.step == null
    ? (state.temperatures[id] ?? null)
    : valueInStep(state.heat.series.avg[id], choice.step);

/* ---- what was chosen ---- */

export const choice = {
  minutes: +(recall('warm-range') ?? 60), // the period
  lines: recalledLines(), // the sensors that have a line in the chart
  sensor: null, // the one that is marked on the model, with its details
  step: null, // a moment in the past, as a step of the period; null is now
};
const colorSlots = {}; // sensor id -> which colour of the theme its line has

function recalledLines() {
  try {
    return JSON.parse(recall('warm-lines')) ?? [];
  } catch {
    return [];
  }
}

export const colorOf = (id) => theme.lines[colorSlots[id] ?? 0];

/** Leaves only lines of sensors that exist. A line keeps its colour as long as it is there. */
export function seatLines() {
  if (!choice.lines.some(sensorOf)) {
    const parts = Object.entries(state.current?.pc?.parts ?? {});
    const disk = parts.find(([, part]) => part === 'm2')?.[0] ?? 'd0';
    choice.lines = ['pkg', 'gpu', 'gpu2', 'vrm', disk].filter(sensorOf);
    if (!choice.lines.length)
      choice.lines = sensors()
        .slice(0, 3)
        .map((s) => s.id);
  }
  for (const id in colorSlots) if (!choice.lines.includes(id)) delete colorSlots[id];
  for (const id of choice.lines) {
    const taken = Object.values(colorSlots);
    colorSlots[id] ??= Math.max(
      0,
      theme.lines.findIndex((_, slot) => !taken.includes(slot)),
    );
  }
}

const drawnBySensor = [];
const drawnByMoment = [];
export const onPick = (...parts) => drawnBySensor.push(...parts);
export const onMoment = (...parts) => drawnByMoment.push(...parts);

/** A click on a sensor: marks it and gives it a line. Another click takes both away. */
export function pick(id) {
  const hasLine = choice.lines.includes(id);
  if (hasLine && choice.sensor === id) {
    if (choice.lines.length > 1) choice.lines = choice.lines.filter((other) => other !== id);
    choice.sensor = null;
  } else {
    choice.sensor = id;
    const full = choice.lines.length >= theme.lines.length;
    if (!hasLine) choice.lines = [...choice.lines.slice(full ? 1 : 0), id];
  }
  remember('warm-lines', JSON.stringify(choice.lines));
  seatLines();
  drawnBySensor.forEach((draw) => draw());
}

/** The model, the list and the line in the chart move together. null, or after the end, is now. */
export function goToStep(step) {
  choice.step = step == null || step >= state.steps.length ? null : Math.max(0, step);
  drawnByMoment.forEach((draw) => draw());
}
