/* Every heat sensor: the list, the chart of the chosen ones, and one moment in time. */

import { heatPlace, theme, tileStyle } from './colors.js';
import { drawLegend, drawLines, empty, sparkline } from './chart.js';
import { drawCores } from './cores.js';
import {
  choice,
  colorOf,
  goToStep,
  isCore,
  pick,
  sensorOf,
  sensors,
  state,
  valueOf,
} from './state.js';
import { $, el, toggle } from './tools.js';
import { degrees, num, tr, when } from './words.js';

/* ---- the list ---- */

let numbers = {}; // sensor id -> the element with its number

export function drawSensors() {
  if (!state.heat) return;
  const focused = document.activeElement?.id;
  numbers = {};
  const groups = Object.entries(state.heat.groups)
    .map(([group, title]) => [title, sensors().filter((s) => s.group === group)])
    .filter(([, list]) => list.length);
  $('h-list').replaceChildren(
    ...groups.map(([title, list]) => {
      const rows = list.filter((s) => !isCore(s.id)).map(sensorRow); // cores have their own part
      return el('div', {}, el('h3', { textContent: title }), ...rows);
    }),
  );
  if (focused?.startsWith('h-')) $(focused)?.focus({ preventScroll: true });
  drawTemperatures();
}

function sensorRow({ id, name }) {
  const { stats, series } = state.heat;
  const range = stats[id]
    ? tr('from {0} to {1}', degrees(stats[id].min), degrees(stats[id].max))
    : tr('There are no measurements in the period');
  const hasLine = choice.lines.includes(id);
  numbers[id] = el('b');
  const row = toggle(
    hasLine,
    { className: 'sr', id: `h-${id}`, onclick: () => pick(id) },
    el('u'),
    el('span', {}, name, el('small', { textContent: range })),
    sparkline(series.avg[id]),
    numbers[id],
  );
  if (hasLine) row.style.setProperty('--c', colorOf(id));
  return row;
}

/** The numbers of the chosen moment: in the list, on the cores and beside the scale. */
export function drawTemperatures() {
  for (const [id, element] of Object.entries(numbers)) {
    const value = valueOf(id);
    element.textContent = value == null ? '–' : `${num(value)}°`;
    element.style = tileStyle(value);
    element.title = value == null ? tr('Not available') : '';
  }
  drawCores();
  drawScale();
}

/** The scale beside the model, with the coldest and the hottest sensor marked on it. */
function drawScale() {
  const values = sensors()
    .map((s) => valueOf(s.id))
    .filter((v) => v != null);
  const ends = values.length > 1 ? [Math.min(...values), Math.max(...values)] : [];
  const [low, high] = [theme.heat[0][0], theme.heat.at(-1)[0]];
  const label = (value, props) =>
    el('span', {
      ...props,
      style: `bottom:${(heatPlace(value) * 100).toFixed(1)}%`,
      textContent: `${num(value)}°`,
    });
  const ticks = [0, 1, 2, 3]
    .map((i) => Math.round(low + ((high - low) * i) / 3))
    .filter((tick) => ends.every((end) => Math.abs(end - tick) > 6)); // no room for both
  $('scale').replaceChildren(
    ...ticks.map((tick) => label(tick)),
    ...ends.map((end) => label(end, { className: 'end' })),
  );
}

/* ---- the marked sensor, in words ---- */

export function drawMarked() {
  const box = $('pick');
  const sensor = choice.sensor && sensorOf(choice.sensor);
  if (!sensor) {
    box.className = 'small soft';
    box.textContent = sensors().length ? aboutTheModel(state.current?.pc ?? {}) : '';
    return;
  }
  const { id, name, raw, place, limit, note } = sensor;
  const value = valueOf(id);
  const stats = state.heat.stats[id];
  box.className = '';
  box.replaceChildren(
    el('b', { textContent: name }),
    raw ? ` (${raw})` : '',
    `: ${value == null ? tr('Not available') : degrees(value)}. `,
    place ? `${place}. ` : '',
    limit ? `${tr("The maker's limit: {0}.", degrees(limit))} ` : '',
    stats
      ? `${tr(
          'In the chosen period: {0} on average, {1} at most, at {2}.',
          degrees(stats.avg, 1),
          degrees(stats.max),
          when(stats.max_ts),
        )} `
      : '',
    sensor.name_is_certain ? '' : el('span', { className: 'soft', textContent: `${note}.` }),
  );
}

function aboutTheModel({ picture, picture_is_own, picture_is_this_board }) {
  if (picture_is_this_board) {
    return tr(
      'The places on the board are from the file of this board. The cores are drawn larger, and the graphics card and the disk stand beside the board in a general form. In the thermal view, the colour between two sensors is an estimate.',
    );
  }
  if (picture_is_own) {
    return tr(
      'This is your own 3D model, {0}. A sensor whose place is not in it is only in the list. In the thermal view, the colour between two sensors is an estimate.',
      picture,
    );
  }
  if (picture === 'laptop') {
    return tr(
      'This is a drawing of a laptop in general, not of this one. A sensor whose place is not known is only in the list. In the thermal view, the colour between two sensors is an estimate.',
    );
  }
  return tr(
    'This is a drawing of a PC in general, not of this board. A sensor whose place is not known is only in the list. In the thermal view, the colour between two sensors is an estimate.',
  );
}

/* ---- the chart, and the moment that is chosen on it ---- */

let moveMarker = null;

export function drawChart() {
  const box = $('c-temp');
  const { heat, steps } = state;
  moveMarker = null;
  if (!heat) {
    empty(box, tr('There are no readings in this period yet.'));
    return;
  }
  const lines = choice.lines.filter(sensorOf).map((id) => {
    const { name, short } = sensorOf(id);
    return { name, short, color: colorOf(id), values: heat.series.avg[id] };
  });
  drawLegend($('legend'), lines);
  moveMarker = drawLines(box, 340, steps, lines, {
    label: tr('The temperature of the chosen sensors over time'),
    from: heat.series.start,
    to: heat.end,
    gap: Math.max(150000, heat.series.step_ms * 2.5),
    names: true,
    peak: true,
    marks: otherCards(heat),
    onPick: goToStep,
  });
  moveMarker?.(choice.step);
}

/** From these moments on, the line of the graphics card is of another card. */
function otherCards({ graphics_cards: cards = [], start, end }) {
  const isShort = (from, to = end) => to - from < (end - start) / 100; // too short to be seen
  const seen = cards.filter(({ ts }, i) => !isShort(ts, cards[i + 1]?.ts));
  return seen
    .filter(({ card }, i) => i > 0 && card !== seen[i - 1].card)
    .map(({ ts, card }) => ({ x: ts, text: card }));
}

export function drawMoment() {
  const { steps } = state;
  const now = choice.step == null;
  const time = now ? null : when(steps[choice.step]);
  $('m-at').value = choice.step ?? steps.length;
  $('m-time').textContent = now ? tr('Now') : time;
  document.querySelector('#map h2').textContent = !sensors().length
    ? tr('The parts of the PC')
    : now
      ? tr('Where the heat is now')
      : tr('Where the heat was at {0}', time);
  moveMarker?.(choice.step);
}

/* ---- playing the period like a film ---- */

const FILM = 12000; // milliseconds for the whole period
let frame = 0;

export const isPlaying = () => frame !== 0;

function stopFilm() {
  cancelAnimationFrame(frame);
  frame = 0;
  $('m-play').textContent = tr('Play');
}

export function playOrStop() {
  if (isPlaying()) {
    stopFilm();
    return;
  }
  const count = state.steps.length;
  if (!count) return;
  const first = choice.step ?? 0;
  const start = performance.now();
  let shown = -1;
  const next = (time) => {
    const step = first + Math.floor(((time - start) / FILM) * count);
    if (step >= count) {
      stopFilm();
      goToStep(null);
      return;
    }
    if (step !== shown) goToStep((shown = step));
    frame = requestAnimationFrame(next);
  };
  $('m-play').textContent = tr('Stop');
  frame = requestAnimationFrame(next);
}
