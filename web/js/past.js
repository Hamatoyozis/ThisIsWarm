/* The chosen period: power and load, the table of temperatures, peaks, alerts and marked jobs. */

import { tileStyle, theme } from './colors.js';
import { drawLegend, drawLines, empty } from './chart.js';
import { reading } from './now.js';
import { coreLabel, sensors, state } from './state.js';
import { $, el, soft, tableHead } from './tools.js';
import { degrees, num, percent, quantity, span, tr, when } from './words.js';

const CHARTS = [
  {
    id: 'c-power',
    metric: 'power',
    options: { label: tr('Power over time'), unit: ' W', min: 0 },
  },
  {
    id: 'c-load',
    metric: 'load',
    options: { label: tr('Load over time'), unit: '%', min: 0, max: 100, step: 25 },
  },
];

export function drawPowerAndLoad() {
  const { history } = state;
  if (!history) {
    for (const { id } of CHARTS) empty($(id), tr('There are no readings in this period yet.'));
    return;
  }
  const { columns, rows, bucket_seconds } = history.series;
  const times = rows.map(([time]) => time);
  const column = (name) => rows.map((row) => row[columns.indexOf(name)]);
  for (const { id, metric, options } of CHARTS) {
    const { unit } = options;
    const lines = [
      { name: tr('CPU'), color: 'var(--cpu)', unit, values: column(`cpu_${metric}.avg`) },
      { name: tr('Graphics card'), color: 'var(--gpu)', unit, values: column(`gpu_${metric}.avg`) },
    ].filter((line) => line.values.some((value) => value != null));
    const box = $(id);
    box.parentElement.hidden = metric === 'power' && !lines.length;
    drawLegend(box.previousElementSibling, lines);
    drawLines(box, 190, times, lines, {
      ...options,
      from: Date.parse(history.from),
      to: Date.parse(history.to),
      gap: bucket_seconds * 2500,
    });
  }
}

/** The title of the big chart, what its points are, and all of its numbers as a table. */
export function drawPeriod() {
  const { heat, history } = state;
  if (!heat || !history) {
    $('t-title').textContent = tr('Temperature over time');
    $('cover').textContent = '';
    $('table').replaceChildren();
    return;
  }
  const { stats, series } = heat;
  const hottest = sensors()
    .filter((s) => stats[s.id])
    .reduce((a, b) => (a && stats[a.id].max >= stats[b.id].max ? a : b), null);
  $('t-title').textContent = hottest
    ? tr(
        'The highest in the period: {0}, {1}, at {2}',
        degrees(stats[hottest.id].max),
        hottest.name,
        when(stats[hottest.id].max_ts),
      )
    : tr('There are no temperatures in this period');

  const covered = history.coverage.percent_of_period;
  const holes = tr(
    'The measurements cover {0} of the period, so a hotter peak may not have been measured.',
    percent(covered),
  );
  const points = tr(
    'Every point is the average of {0}, so a short peak is higher than the line. Sensors are chosen in the list above, up to {1} together.',
    span(series.step_ms / 1000),
    theme.lines.length,
  );
  $('cover').textContent = covered < 95 ? `${points} ${holes}` : points;

  const names = [
    tr('Sensor'),
    tr('Now'),
    tr('Minimum'),
    tr('Average'),
    tr('Maximum'),
    tr('Time of the maximum'),
    tr('Limit'),
  ];
  $('table').replaceChildren(tableHead(names), el('tbody', {}, ...sensors().map(sensorRow)));
}

function sensorRow({ id, name, limit }) {
  const stats = state.heat.stats[id];
  const missing = tr('Not available');
  const cell = (textContent) => el('td', { textContent });
  const degree = (value, digits) => cell(value == null ? missing : degrees(value, digits));
  return el(
    'tr',
    {},
    cell(name),
    degree(state.temperatures[id]),
    degree(stats?.min),
    degree(stats?.avg, 1),
    degree(stats?.max),
    cell(stats ? when(stats.max_ts) : missing),
    limit == null ? cell(tr('Not published')) : degree(limit),
  );
}

/* ---- the hottest moments, and what ran then ---- */

export function drawPeaks() {
  const peaks = state.board?.peaks?.peaks ?? [];
  $('peaks').replaceChildren(
    ...(peaks.length
      ? peaks.map(peakRow)
      : [soft(tr('No peak was measured in this period yet.'), 'li')]),
  );
}

function peakRow({ value, ts, core, cpu_power_w: watts, top_programs }) {
  const notes = [
    core == null ? '' : tr('Core {0}', coreLabel(core)),
    watts == null ? '' : quantity(watts, 'W'),
  ];
  const programs = (top_programs ?? [])
    .slice(0, 3)
    .map(({ name, cpu_percent }) =>
      el('div', {}, `${name} `, soft(`${num(cpu_percent, 1)}%`, 'span')),
    );
  return el(
    'li',
    { className: 'peak' },
    el('b', { textContent: `${num(value)}°`, style: tileStyle(value) }),
    el(
      'div',
      {},
      el('div', { textContent: when(ts) }),
      el('div', { className: 'small soft', textContent: notes.filter(Boolean).join(', ') }),
    ),
    el(
      'div',
      {},
      ...(programs.length ? programs : [soft(tr('No programs were recorded'), 'span')]),
    ),
  );
}

/* ---- alerts ---- */

const SEVERITY = { critical: tr('Critical'), warning: tr('Warning'), info: tr('Information') };
const inUnit = (value, unit) => (!unit || unit === '°C' ? degrees(value) : quantity(value, unit));

export function drawAlerts() {
  const { alerts = [], rules = [] } = state.board?.alerts ?? {};
  const limits = rules
    .filter((rule) => rule.above != null)
    .map(({ title, id, above, unit }) => tr('{0} from {1}', title ?? id, inUnit(above, unit)));
  $('alerts').replaceChildren(
    ...(alerts.length ? alerts.slice(0, 8).map(alertRow) : [soft(tr('There was no alert.'), 'li')]),
  );
  if (!limits.length) return;
  $('alerts').append(
    el('li', {
      className: 'small soft',
      style: 'padding-top:12px',
      textContent: `${tr('Limits:')} ${limits.join(' · ')}`,
    }),
  );
}

function alertRow({ severity, title, ts, active, worst, metric, unit }) {
  let how = '';
  if (worst != null && metric === 'disk_margin')
    how = tr(', {0} left to the limit', degrees(worst));
  else if (worst != null) how = tr(', reached {0}', inUnit(worst, unit));
  const time = when(ts) + (active ? tr(', still active') : '') + how;
  return el(
    'li',
    { style: 'padding:10px 0;border-top:1px solid var(--line)' },
    el('b', { textContent: `${severity === 'info' ? 'ⓘ' : '⚠'} ${title}` }),
    soft(` (${SEVERITY[severity] ?? severity})`, 'span'),
    el('div', { className: 'small', textContent: time }),
  );
}

/* ---- jobs that an agent marked ---- */

export function drawJobs() {
  const jobs = state.board?.jobs?.jobs ?? [];
  if (!jobs.length) {
    $('jobs').replaceChildren(
      el('p', {
        className: 'soft',
        style: 'margin-top:12px',
        textContent: tr(
          'No job was marked yet. An agent such as Claude marks a start and an end, and this shows how hot it got in between.',
        ),
      }),
    );
    return;
  }
  const rows = jobs
    .slice(0, 8)
    .map(({ name, ts, running, duration_seconds, cpu_temp_max }) =>
      el(
        'tr',
        {},
        el('td', { textContent: name }),
        el('td', { textContent: when(ts) }),
        el('td', { textContent: running ? tr('still running') : span(duration_seconds) }),
        el('td', {}, running ? soft('–', 'span') : reading(cpu_temp_max)),
      ),
    );
  const names = [tr('Job'), tr('Start'), tr('Length'), tr('CPU peak')];
  $('jobs').replaceChildren(
    el('table', { style: 'margin-top:12px' }, tableHead(names), el('tbody', {}, ...rows)),
  );
}
