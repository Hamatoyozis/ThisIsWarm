/* A measurement: one button starts it, the same button ends it, and then every sensor says what
   changed since the minute before the start. */

import { isBusy, run } from './actions.js';
import { drawBars, drawLegend, drawLines } from './chart.js';
import { largestOf } from './change.js';
import { choice, colorOf, sensorOf, sensors, state } from './state.js';
import { $, average, el, tableHead } from './tools.js';
import {
  degrees,
  MINUTE,
  num,
  quantity,
  signed,
  signedDegrees,
  span,
  stopwatch,
  tr,
  when,
} from './words.js';

/** The mark of a measurement from this button. The desktop program uses the same one, so that both
    control one measurement. */
const MARK = 'page';
const REAL = 2; // degrees

let shown = null; // id of the measurement in the report, or null for the last one
let against = null; // id of the one that it is compared with

export const running = () => state.measuring.find((m) => m.note === MARK);

export async function startOrStop() {
  const measurement = running();
  if (measurement) {
    const stopped = await run('stop_job', { job: String(measurement.id) }, 'g-say', '');
    if (!stopped) return;
    shown = against = null;
    $('report').scrollIntoView({ block: 'start' });
    return;
  }
  const typed = $('g-name').value.trim();
  const time = when(Date.now());
  // a job can also be called by its number, so a name is not a number
  const isNumber = /^\d+$/.test(typed);
  let name = !typed || isNumber ? tr('Measurement {0}{1}', typed ? `${typed}, ` : '', time) : typed;
  if (state.measuring.some((m) => m.name === name)) name += ` (${new Date().getSeconds()})`;
  if (await run('start_job', { name, note: MARK }, 'g-say', '')) $('g-name').value = '';
}

/** The average of the last seconds: one reading jumps too much to be shown as a change. */
function smooth(id) {
  const values = state.trail
    .slice(-5)
    .map(({ values: v }) => v[id])
    .filter((v) => v != null);
  return values.length ? average(values) : null;
}

/** What changed so far, for every sensor, in a measurement that still runs. */
function changeSoFar({ before }) {
  return sensors().map(({ id, name }) => {
    const now = smooth(id);
    return { name, value: now == null || before[id] == null ? null : now - before[id] };
  });
}

/* ---- the button ---- */

/** keepWords: what an action said about itself stays under the button. */
export function drawButton(keepWords) {
  const measurement = running();
  const button = $('g-go');
  button.disabled = isBusy();
  button.className = measurement ? 'go on' : 'go';
  button.textContent = measurement
    ? tr('Stop the measurement {0}', stopwatch(Date.now() - measurement.ts))
    : tr('Start a measurement');
  $('g-name').hidden = Boolean(measurement);
  $('g-name').disabled = isBusy();

  const say = $('g-say');
  if (isBusy() || (keepWords && say.textContent)) return;
  if (!measurement) {
    say.textContent = tr(
      'One click starts it. A second click stops it and shows what changed at every sensor.',
    );
    return;
  }
  const largest = largestOf(changeSoFar(measurement).filter(({ value }) => value != null));
  say.replaceChildren(
    `${measurement.name}: `,
    ...(largest
      ? [
          `${tr('The largest change so far: {0},', largest.name)} `,
          el('b', { textContent: signedDegrees(largest.value) }),
          tr('. The page may be closed, the measurement goes on.'),
        ]
      : [tr('Measuring…')]),
  );
}

/* ---- the report ---- */

export function drawReport() {
  const now = running();
  const all = (state.board?.measurements ?? []).filter((m) => m.heat);
  const ended = all.filter((m) => !m.running && m.id !== now?.id);
  const measurement = now
    ? all.find((m) => m.id === now.id)
    : (ended.find((m) => m.id === shown) ?? ended[0]);

  $('report').hidden = !now && !measurement;
  if (!now && !measurement) return;
  if (now) drawRunning(now);
  else drawResult(measurement);
  drawReportChart(now, measurement);
  $('r-table').closest('details').hidden = Boolean(now);
  $('r-table').replaceChildren(...(now ? [] : numbersOf(measurement.heat)));
  drawComparison(now ? null : measurement, ended);
}

/** A sensor that is gone since the measurement still has the name that was kept with it. */
const nameOf = (id, heat) => sensorOf(id)?.name ?? heat?.names?.[id] ?? id;

function sensorsOf(heat) {
  const order = (id) => sensors().findIndex((s) => s.id === id);
  return Object.keys(heat.sensors).sort((a, b) => order(a) - order(b));
}

function drawRunning(measurement) {
  $('r-title').textContent = tr('Measuring now: {0}', measurement.name);
  $('r-say').textContent = tr(
    'Every bar is the current reading minus the average of the minute before the start.',
  );
  $('r-note').textContent = '';
  const rows = changeSoFar(measurement);
  drawBars(
    $('r-bars'),
    rows.map((row) => ({ ...row, strong: Math.abs(row.value ?? 0) >= REAL })),
    6,
  );
}

function drawResult({ name, ts, duration_seconds, heat }) {
  const rows = sensorsOf(heat).map((id) => ({
    ...heat.sensors[id],
    name: nameOf(id, heat),
    value: heat.sensors[id].change ?? null,
  }));
  const warmer = rows.filter((row) => row.at_end === 'up');
  const cooler = rows.filter((row) => row.at_end === 'down');
  const cameBack = rows.filter(
    (row) => row.at_end === 'same' && row.during && row.during !== 'same',
  );

  $('r-title').textContent = rows.some((row) => row.value != null)
    ? resultTitle(name, warmer.length, cooler.length)
    : tr('{0}: there is no measurement from before the start to compare with', name);
  $('r-say').textContent = resultInWords(rows, [...warmer, ...cooler], cameBack.length, heat.load);
  const short =
    duration_seconds < 180
      ? ` ${tr(
          'The measurement is short: the motherboard and the disks warm up slowly, and a few minutes give a more reliable picture.',
        )}`
      : '';
  $('r-note').textContent = tr(
    '{0}, {1}. Every bar is the average of the end of the measurement minus the average of the minute before the start. Dark: a change within the usual noise of that sensor. The temperature of the room is not measured.{2}',
    when(ts),
    span(duration_seconds),
    short,
  );
  drawBars(
    $('r-bars'),
    rows.map((row) => ({
      name: row.name,
      value: row.value,
      strong: row.at_end !== 'same',
      title: tr('{0}° before, {1}° at the end', num(row.before, 1), num(row.end, 1)),
    })),
    6,
  );
}

function resultTitle(name, warmer, cooler) {
  if (!warmer && !cooler) return tr('{0}: at the end the heat was as before', name);
  const parts = [];
  if (warmer === 1) parts.push(tr('one sensor got warmer'));
  else if (warmer) parts.push(tr('{0} sensors got warmer', warmer));
  if (cooler === 1) parts.push(tr('one sensor got cooler'));
  else if (cooler) parts.push(tr('{0} sensors got cooler', cooler));
  return tr('{0}: {1}', name, parts.join(', '));
}

function resultInWords(rows, changed, cameBack, load) {
  const largest = largestOf(changed);
  const hottest = rows.reduce((a, b) => (a && a.max >= b.max ? a : b), null);
  const parts = [
    largest && tr('The largest change: {0}, {1}.', largest.name, signedDegrees(largest.value)),
    cameBack === 1 &&
      tr('One sensor changed during the measurement and went back to its earlier level.'),
    cameBack > 1 &&
      tr(
        '{0} sensors changed during the measurement and went back to their earlier level.',
        cameBack,
      ),
    hottest && tr('The hottest: {0}, {1}.', degrees(hottest.max), hottest.name),
    ...loadInWords(load),
  ];
  return parts.filter(Boolean).join(' ');
}

const LOAD = [
  ['cpu_power', tr('The CPU')],
  ['gpu_power', tr('The graphics card')],
];

/** Heat follows the load, so the load is always told together with it. */
function loadInWords(load) {
  const known = LOAD.filter(([key]) => load[key]?.before != null);
  if (!known.length) return [];
  const watts = known.map(([key, name]) =>
    tr(
      '{0}: {1} before, {2} on average during the measurement',
      name,
      quantity(load[key].before, 'W'),
      quantity(load[key].avg, 'W'),
    ),
  );
  const change = Math.max(...known.map(([key]) => Math.abs(load[key].avg - load[key].before)));
  const verdict =
    change >= 15
      ? tr(
          'The load changed, so part of the change in heat is expected and says nothing by itself about the cooling.',
        )
      : tr('The load hardly changed.');
  return [`${watts.join('. ')}.`, verdict];
}

/** The stored readings, and after them the last ones, which are not stored yet. */
function drawReportChart(now, measurement) {
  const series = measurement?.heat?.series;
  const count = series ? (Object.values(series.values)[0]?.length ?? 0) : 0;
  const times = Array.from({ length: count }, (_, i) => series.first + (i + 0.5) * series.step_ms);
  const from = now ? Math.max(now.ts - MINUTE, times.at(-1) ?? 0) : Infinity;
  const fresh = state.trail.filter(({ ts }) => ts > from);

  const lines = choice.lines
    .filter((id) => sensorOf(id) && (series?.values[id] || fresh.length))
    .map((id) => ({
      name: nameOf(id),
      short: sensorOf(id).short,
      color: colorOf(id),
      values: [
        ...(series?.values[id] ?? times.map(() => null)),
        ...fresh.map(({ values }) => values[id] ?? null),
      ],
    }));
  drawLegend($('r-legend'), lines);
  const xs = [...times, ...fresh.map(({ ts }) => ts)];
  if (xs.length < 2) return;
  drawLines($('r-chart'), 240, xs, lines, {
    label: tr('The temperature from a minute before the measurement to its end'),
    gap: 1.5 * MINUTE,
    names: true,
    marks: [{ x: (now ?? measurement).ts, text: tr('start') }],
  });
}

function numbersOf(heat) {
  const cell = (value, write) =>
    el('td', { textContent: value == null ? tr('Not available') : write(value) });
  const degree = (value) => cell(value, (v) => degrees(v, 1));
  const rows = sensorsOf(heat).map((id) => {
    const { before, avg, max, end, change } = heat.sensors[id];
    const name = el('td', { textContent: nameOf(id, heat) });
    const numbers = [before, avg, max, end].map(degree);
    return el('tr', {}, name, ...numbers, cell(change, signedDegrees));
  });
  const names = [
    tr('Sensor'),
    tr('Before'),
    tr('Average'),
    tr('Highest'),
    tr('At the end'),
    tr('Change'),
  ];
  return [tableHead(names), el('tbody', {}, ...rows)];
}

/* ---- one measurement against another ---- */

/** Did the new fan help? The difference between a measurement before it and one after it. */
function drawComparison(measurement, ended) {
  const box = $('r-old');
  if (!measurement || ended.length < 2) {
    box.replaceChildren();
    return;
  }
  const others = ended.filter((m) => m.id !== measurement.id);
  const other =
    others.find((m) => m.id === against) ?? others.find((m) => m.ts < measurement.ts) ?? others[0];

  const bars = el('div', { className: 'diff' });
  box.replaceChildren(
    el(
      'div',
      { className: 'pickone' },
      list('r-show', tr('Measurement'), ended, measurement, (id) => {
        shown = id;
        drawReport();
      }),
      list('r-to', tr('against'), others, other, (id) => {
        [shown, against] = [measurement.id, id];
        drawReport();
      }),
    ),
    el('p', {
      style: 'margin-top:10px',
      textContent: tr(
        'The difference in the average of every sensor between the two measurements. {0}',
        fairness(measurement.heat.load, other.heat.load),
      ),
    }),
    bars,
  );
  drawBars(bars, differences(measurement.heat, other.heat));
}

function list(id, label, measurements, chosen, choose) {
  const options = measurements.map((m) =>
    el('option', {
      value: m.id,
      textContent: `${m.name}, ${when(m.ts)}`,
      selected: m.id === chosen.id,
    }),
  );
  const onchange = (event) => choose(+event.target.value);
  return el(
    'span',
    {},
    el('label', { htmlFor: id, textContent: `${label} ` }),
    el('select', { id, onchange }, ...options),
  );
}

function differences(one, other) {
  return sensors()
    .filter(({ id }) => one.sensors[id] && other.sensors[id])
    .map(({ id, name }) => {
      const [a, b] = [one.sensors[id], other.sensors[id]];
      const value = Math.round((a.avg - b.avg) * 10) / 10;
      const noise = Math.max(
        REAL,
        a.counts_as_change_from ?? REAL,
        b.counts_as_change_from ?? REAL,
      );
      return { name, value, strong: Math.abs(value) >= noise };
    });
}

function fairness(one, other) {
  const difference = (key) => (one[key] && other[key] ? one[key].avg - other[key].avg : null);
  const [cpu, gpu] = [difference('cpu_power'), difference('gpu_power')];
  if (Math.max(Math.abs(cpu ?? 0), Math.abs(gpu ?? 0)) < 15) {
    return tr('The load was similar in both, so the comparison is fair.');
  }
  const watts = (value) => `${signed(value)} W`;
  const parts = [
    cpu == null ? '' : tr('the CPU {0}', watts(cpu)),
    gpu == null ? '' : tr('the graphics card {0}', watts(gpu)),
  ];
  return tr('The load was not the same: {0}.', parts.filter(Boolean).join(', '));
}
