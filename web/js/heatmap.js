/* The heat map: a row for every sensor, a column for every step of the period. */

import { changeColor, css, gradient, heatColor, theme } from './colors.js';
import { choice, goToStep, sensors, state, valueInStep } from './state.js';
import { $, chips, clamp, el, recall, remember } from './tools.js';
import { num, signedDegrees, tr, when } from './words.js';

const ROW = 20;
const SPACE = 8; // between two groups of sensors

let mode = recall('warm-map') === 'move' ? 'move' : 'heat';

export function drawHeatMap() {
  const box = $('p-map');
  const choices = [
    ['heat', tr('Temperature')],
    ['move', tr('Change from the average')],
  ];
  chips('p-mode', choices, mode, (key) => {
    mode = key;
    remember('warm-map', key);
    drawHeatMap();
  });
  drawKey();
  const { heat, steps } = state;
  if (!heat) {
    box.replaceChildren();
    return;
  }
  const rows = placeRows(sensors().filter((s) => heat.series.avg[s.id]));
  const height = rows.length ? rows.at(-1).top + ROW : 0;
  const canvas = el('canvas', { tabIndex: -1 });
  canvas.setAttribute('role', 'img');
  canvas.setAttribute(
    'aria-label',
    tr('A heat map of every sensor over time; the numbers are in the table below'),
  );
  canvas.style.height = `${height}px`;
  const names = rows.map(({ sensor, space }) =>
    el('div', { style: `height:${ROW}px;margin-top:${space}px`, textContent: sensor.short }),
  );
  const times = [steps[0], steps[Math.floor(steps.length / 2)], heat.end];
  const tip = el('div', { className: 'tip', hidden: true });
  box.replaceChildren(
    canvas,
    el('div', { className: 'names' }, ...names),
    el(
      'div',
      { className: 'axis', style: 'margin-top:4px' },
      ...times.map((time) => el('span', { textContent: when(time) })),
    ),
    tip,
  );
  paint(canvas, rows, height);
  followPointer(canvas, rows, tip);
}

/** The line of colours above the map, with the words at its ends. */
function drawKey() {
  const stops = mode === 'move' ? theme.change : theme.heat;
  const bar = el('i', { style: `background:${gradient(stops, '90deg')}` });
  const [low, high] =
    mode === 'move'
      ? [tr('Cooler by 10° or more'), tr("Warmer by 10° or more than that sensor's own average")]
      : [`${stops[0][0]}°`, `${stops.at(-1)[0]}°`];
  $('p-ramp').replaceChildren(low, bar, high);
}

/** Where every row begins. A new group of sensors begins after a space. */
function placeRows(list) {
  let top = 0;
  return list.map((sensor, i) => {
    const space = i && sensor.group !== list[i - 1].group ? SPACE : 0;
    top += (i ? ROW : 0) + space;
    return { sensor, top, space };
  });
}

function paint(canvas, rows, height) {
  const width = canvas.clientWidth;
  const density = Math.min(2, devicePixelRatio || 1);
  canvas.width = width * density;
  canvas.height = height * density;
  const context = canvas.getContext('2d');
  context.scale(density, density);

  const { series, stats } = state.heat;
  const column = width / state.steps.length;
  for (const { sensor, top } of rows) {
    const usual = stats[sensor.id].avg;
    state.steps.forEach((_, step) => {
      const value = valueInStep(series.avg[sensor.id], step);
      if (value == null) return;
      context.fillStyle = css(mode === 'move' ? changeColor(value - usual) : heatColor(value));
      context.fillRect(step * column, top, column + 0.5, ROW - 2);
    });
  }
}

function followPointer(canvas, rows, tip) {
  const { series, stats } = state.heat;
  const { steps } = state;
  const find = (event) => {
    const { left, top, width } = canvas.getBoundingClientRect();
    const x = event.clientX - left;
    const step = clamp(Math.floor((x / width) * steps.length), 0, steps.length - 1);
    const row = rows.findLast((r) => event.clientY - top >= r.top) ?? rows[0];
    return { x, step, row };
  };
  canvas.addEventListener('pointermove', (event) => {
    const { x, step, row } = find(event);
    const { id, name } = row.sensor;
    const value = valueInStep(series.avg[id], step);
    const known = value != null;
    tip.replaceChildren(
      el('div', { textContent: `${name}, ${when(steps[step])}` }),
      el(
        'div',
        {},
        el('b', { textContent: known ? `${num(value, 1)}°` : tr('Not available') }),
        known ? ` ${tr('{0} from the average', signedDegrees(value - stats[id].avg))}` : '',
      ),
    );
    tip.hidden = false;
    tip.style.top = `${row.top + ROW + 6}px`;
    const room = canvas.clientWidth - tip.offsetWidth;
    tip.style.left = `${canvas.offsetLeft + clamp(x + 12, 0, Math.max(0, room))}px`;
  });
  canvas.addEventListener('pointerleave', () => (tip.hidden = true));
  canvas.addEventListener('click', (event) => {
    const { step, row } = find(event);
    choice.sensor = row.sensor.id;
    goToStep(step);
  });
}
