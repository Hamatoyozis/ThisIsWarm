/* The log of findings: crashes, heat, wear, and what the PC was doing before them. */

import { act } from './actions.js';
import { call } from './api.js';
import { state } from './state.js';
import { $, chips, el, soft } from './tools.js';
import { num, tr, when } from './words.js';

const SEVERITY = {
  critical: tr('⛔ Critical'),
  warning: tr('⚠ Warning'),
  info: tr('ⓘ Information'),
};
const STATE = { over: tr('Over'), handled: tr('Handled') };
/** The names of the facts that a finding rests on. */
const LABELS = {
  event: tr('Event'),
  started_again: tr('Started again'),
  last_event_before: tr('The last event before'),
  shutdown_requested: tr('Shutdown requested'),
  fast_startup_error: tr('Fast startup error'),
  bugcheck_code: tr('Crash code'),
  last_reading: tr('The last reading before'),
  sleep_in_progress: tr('Stage of shutdown or sleep'),
  device_name: tr('Device'),
  bus_device_function: tr('Place on the board'),
  corrected_status: tr('Kind of error'),
  device: tr('Identifier'),
  days: tr('Days'),
  last: tr('Last update'),
  last_on: tr('Installed'),
  drive: tr('Drive'),
  free_gb: tr('Free GB'),
  total_gb: tr('Size GB'),
  free_percent: tr('Free %'),
  threat: tr('Threat'),
  path: tr('Place'),
  program: tr('Program'),
  service: tr('Service'),
  cpu_temp_max: tr('CPU °C'),
  cpu_power: tr('CPU power W'),
  cpu_load: tr('Load %'),
  top_programs: tr('Busy programs'),
  time: tr('Time'),
  value: tr('Value'),
  volume: tr('Drive'),
  code: tr('Code'),
  update: tr('Update'),
};
const label = (key) => LABELS[key] ?? key;

let shown = 'warning'; // or 'info', which is everything

/** What a finding rests on, as text. */
function inWords(value) {
  if (value == null) return tr('Not recorded');
  if (Array.isArray(value)) return value.join(', ');
  if (typeof value === 'object') {
    const known = Object.entries(value).filter(([, v]) => v != null);
    return known.map(([key, v]) => `${label(key)}: ${v}`).join(' · ');
  }
  const text = String(value);
  return text.startsWith('not available') ? tr('The monitor was not running then') : text;
}

/** The same thing on several days is one line with several cases. */
function joinCases(findings) {
  const groups = new Map();
  for (const finding of findings) {
    const key = [finding.kind, finding.title, finding.state].join('|');
    const start = Date.parse(finding.first);
    const group = groups.get(key);
    if (!group) {
      groups.set(key, { ...finding, start, cases: [finding] });
      continue;
    }
    group.cases.push(finding);
    group.count += finding.count;
    group.start = Math.min(group.start, start);
  }
  return [...groups.values()];
}

export function drawFindings() {
  const list = $('f-list');
  const log = state.board?.findings;
  if (!log) {
    list.replaceChildren(soft(tr('There is no log in these readings.'), 'li'));
    return;
  }
  const groups = joinCases(log.findings);
  $('f-title').textContent = title(
    groups.filter((g) => g.state === 'open' && g.severity !== 'info'),
  );
  const choices = [
    ['warning', tr('Warnings and critical')],
    ['info', tr('Everything')],
  ];
  chips('f-filter', choices, shown, (key) => {
    shown = key;
    drawFindings();
  });
  const rows = groups.filter((g) => shown === 'info' || g.severity !== 'info');
  const open = [...list.querySelectorAll('details[open]')].map((d) => d.dataset.id);
  list.replaceChildren(
    ...(rows.length
      ? rows.map((group) => findingRow(group, open))
      : [soft(tr('Nothing was found in the last 30 days.'), 'li')]),
  );
}

function title(waiting) {
  if (!waiting.length) return tr('No finding is waiting');
  const critical = waiting.filter((g) => g.severity === 'critical').length;
  const count =
    waiting.length === 1
      ? tr('One finding is waiting')
      : tr('{0} findings are waiting', waiting.length);
  return (
    count + (critical ? tr(', {0} of them critical', critical) : tr(', none of them critical'))
  );
}

function findingRow(finding, open) {
  const { id, severity, cases, count, start, ts, note } = finding;
  const isOpen = finding.state === 'open';
  const more = (key, summary, content) => {
    const details = el(
      'details',
      { open: open.includes(key) },
      el('summary', { textContent: summary }),
      content,
    );
    details.dataset.id = key;
    return details;
  };
  const facts = Object.entries(finding.evidence ?? {}).filter(([, value]) => value != null);
  const time =
    count > 1 ? tr('{0} times, from {1} to {2}', num(count), when(start), when(ts)) : when(ts);

  return el(
    'li',
    { className: isOpen ? 'find' : 'find done' },
    el('span', {
      className: `sev ${severity}`,
      textContent: isOpen ? SEVERITY[severity] : `✓ ${STATE[finding.state]}`,
    }),
    el(
      'div',
      {},
      el('h3', { textContent: finding.title }),
      el('p', { textContent: finding.detail }),
      el('p', { className: 'small soft', textContent: note ? `${time} · ${note}` : time }),
      cases.length > 1
        ? more(`d${id}`, tr('all {0} cases', cases.length), el('ul', {}, ...cases.map(caseRow)))
        : null,
      facts.length
        ? more(String(id), tr('What this rests on'), el('dl', {}, ...facts.flatMap(evidenceRow)))
        : null,
    ),
    severity !== 'info' && finding.state !== 'over' ? handledButton(finding) : null,
  );
}

const caseRow = ({ ts, count }) =>
  el('li', {
    className: 'small',
    style: 'padding:3px 0',
    textContent: when(ts) + (count > 1 ? tr(', {0} times', num(count)) : ''),
  });

const evidenceRow = ([key, value]) => [
  el('dt', { textContent: label(key) }),
  el('dd', { textContent: inWords(value) }),
];

function handledButton({ id, state: now, cases }) {
  const handled = now === 'handled';
  const change = { id, handled: !handled, all_like_it: cases.length > 1 };
  return el('button', {
    className: 'do',
    type: 'button',
    textContent: handled ? tr('Open again') : tr('Mark as handled'),
    onclick: () => act('mark_finding', change, tr('The log was updated.')),
  });
}

/** The raw Windows log is read only when somebody opens it. */
export async function drawWindowsLog() {
  if (!$('winlog').open) return;
  const box = $('w-list');
  box.replaceChildren(soft(tr('Reading…')));
  try {
    const { events } = await call('get_windows_log', { limit: 60 });
    box.replaceChildren(
      events.length
        ? el('table', {}, el('tbody', {}, ...events.map(eventRow)))
        : soft(tr('No error was recorded.')),
    );
  } catch {
    box.replaceChildren(
      el('p', { textContent: tr('The log could not be read. Close and open to try again.') }),
    );
  }
}

const eventRow = ({ ts, provider, id, message }) =>
  el(
    'tr',
    {},
    el('td', { textContent: when(ts) }),
    el(
      'td',
      {},
      el('span', { textContent: `${provider} ${id}` }),
      el('div', { className: 'small soft', textContent: message ?? '' }),
    ),
  );
