/* The top of the page: what the PC feels right now, in one number and a few facts. */

import { isDemo } from './api.js';
import { css, readableHeatColor } from './colors.js';
import { cards, state } from './state.js';
import { $, el, fact } from './tools.js';
import { ago, degrees, num, percent, quantity, tr } from './words.js';

/** A part of the page that has nothing to show on this PC is hidden, and so is its link. */
export function showSection(id, visible) {
  $(id).hidden = !visible;
  const link = document.querySelector(`nav a[href="#${id}"]`);
  if (link) link.hidden = !visible;
}

const NO_SPACE = ['°', '%'];

/** A value with its unit, for the lists of facts. */
function amount(value, unit, digits = 0) {
  const symbol = unit === '°C' ? '°' : unit;
  const space = NO_SPACE.includes(symbol) ? '' : ' ';
  return el('span', { className: 'num', textContent: num(value, digits) + space + symbol });
}

/** A reading of the monitor. One that was not measured is always the words, never a number. */
export function reading(r, digits = 0) {
  if (r?.available) return amount(r.value, r.unit, digits);
  return el('span', { className: 'na', textContent: tr('Not available'), title: r?.reason || '' });
}

export function drawConnection() {
  const { current, failures } = state;
  const line = $('state');
  const live = current?.available && current.fresh && !failures;
  line.className = live ? 'live' : 'bad';
  line.lastElementChild.textContent = connection(current, failures);

  const notes = [];
  if (!isDemo && current?.pc?.recording) {
    const pc = current.pc.recording;
    notes.push(tr('This is a demonstration with the readings of another PC: {0}', pc));
  } else if (!isDemo && failures > 2) {
    notes.push(
      tr(
        'The monitor does not answer, so the numbers here are not current. ThisIsWarm.exe starts it again.',
      ),
    );
  }
  $('note').replaceChildren(...notes.map((text) => el('div', { textContent: text })));
}

function connection(current, failures) {
  if (failures) return tr('No connection to the monitor');
  if (!current?.available) return tr('Waiting for the first reading');
  return current.fresh ? tr('Live') : tr('The last reading: {0}', ago(current.ts));
}

export function drawNow() {
  drawConnection();
  const { current } = state;
  if (!current?.available) return;
  drawBigNumber(current);
  $('mood').hidden = !current.mood;
  $('mood').textContent = current.mood?.says ?? '';
  const alerts = current.active_alerts?.length;
  $('badge').textContent = alerts ? tr('⚠ Active alert: {0}', alerts) : '';
  $('facts').replaceChildren(...cpuFacts(current));
  $('parts').replaceChildren(...partFacts(current).map((f) => fact(...f)));
}

/** Without a temperature the load takes the big place, and the words say that it is not heat. */
const showsLoad = ({ cpu }) => !cpu.temp_max.available && cpu.load_total.available;

function drawBigNumber(current) {
  const { temp_max: hottest, load_total: load, margin_to_tj_max: left, cores } = current.cpu;
  const big = $('big');
  const say = $('say');
  say.className = hottest.available ? '' : 'long';
  if (hottest.available) {
    big.className = '';
    big.textContent = `${num(hottest.value)}°`;
    big.style.color = css(readableHeatColor(hottest.value));
    const core =
      hottest.of === 'hottest_core' && cores.rows.find((row) => row.temp === hottest.value)?.label;
    say.textContent = sentences(
      core != null && core !== false
        ? tr('Core {0} is the hottest.', core)
        : tr('The temperature of the whole CPU chip.'),
      left.available && tr("{0} are left to the CPU's limit.", degrees(left.value)),
    );
    return;
  }
  big.className = showsLoad(current) ? 'load' : 'none';
  big.textContent = showsLoad(current) ? `${num(load.value)}%` : tr('Not available');
  big.style.color = showsLoad(current) ? 'var(--cpu)' : '';
  say.textContent = sentences(
    showsLoad(current) && tr('This is the load of the CPU, not its heat.'),
    current.pc?.message ?? tr('This CPU gave no temperature.'),
  );
}

const sentences = (...parts) => parts.filter(Boolean).join(' ');

function cpuFacts(current) {
  const { cpu, memory } = current;
  const facts = [
    [tr('CPU power'), cpu.package_power],
    showsLoad(current) ? null : [tr('CPU load'), cpu.load_total],
    [tr('Clock'), cpu.clock],
    [tr('Requested voltage (VID)'), cpu.vid, 3],
  ]
    .filter((row) => row?.[1].available)
    .map(([name, value, digits]) => fact(name, reading(value, digits)));
  if (facts.length < 4 && memory.used.available && memory.total.available) {
    const used = (memory.used.value / memory.total.value) * 100;
    facts.push(fact(tr('PC memory'), amount(used, '%')));
  }
  return facts;
}

/** Everything that has no part of its own on the page: [name, value, note]. */
function partFacts({ disks, memory, whole_pc_power }) {
  const { used, total } = memory;
  return [
    ...cards().flatMap(cardFacts),
    ...disks.map((disk) => [
      tr('Disk {0}', disk.index),
      reading(disk.temp),
      disk.name +
        (disk.warning_temp.available
          ? tr(", maker's warning at {0}", degrees(disk.warning_temp.value))
          : ''),
    ]),
    [
      tr('PC memory'),
      reading(used),
      total.available ? tr('of {0}', quantity(total.value, 'MB')) : '',
    ],
    [tr('Power of the whole PC'), reading(whole_pc_power), tr('This PC has no sensor for it')],
  ];
}

function cardFacts(card) {
  const temperature = card.temp == null ? reading(null) : amount(card.temp, '°');
  const facts = [[card.title, temperature, card.name]];
  if (card.load != null) facts.push([tr('{0}: load', card.title), amount(card.load, '%')]);
  if (card.power != null) {
    const limit = card.power_limit ? tr('of {0}', quantity(card.power_limit, 'W')) : '';
    facts.push([tr('{0}: power', card.title), amount(card.power, 'W'), limit]);
  }
  if (card.mem_used_mb != null) {
    const total = card.mem_total_mb ? tr('of {0}', quantity(card.mem_total_mb, 'MB')) : '';
    facts.push([tr('{0}: memory', card.title), amount(card.mem_used_mb, 'MB'), total]);
  }
  const fan = card.fan ?? card.fan_rpm;
  if (fan != null) {
    const rests = fan === 0 && (card.temp ?? 99) < 60;
    facts.push([
      tr('{0}: fan', card.title),
      amount(fan, card.fan != null ? '%' : 'RPM'),
      rests ? tr('It stands still, and that is normal at low load') : '',
    ]);
  }
  return facts;
}

/* ---- fans, voltages and power: everything else that the board says ---- */

const KINDS = [
  ['Fan', tr('Fans')],
  ['Voltage', tr('Voltages')],
  ['Power', tr('Power')],
  ['Level', tr('Disk life')],
  ['Share', tr('In percent')],
];

export function drawBoardSensors() {
  const answer = state.current?.sensors;
  if (!answer) return;
  const rows = answer.rows
    .map((row) => Object.fromEntries(answer.columns.map((name, i) => [name, row[i]])))
    // a percentage from a file of the user is not the life of a disk
    .map((s) => (s.type === 'Level' && s.key.startsWith('/own/') ? { ...s, type: 'Share' } : s));
  const groups = KINDS.map(([type, title]) => [title, rows.filter((s) => s.type === type)]).filter(
    ([, list]) => list.length,
  );
  const missing = !answer.available && state.current.pc?.kind !== 'virtual';
  showSection('sensors', groups.length > 0 || missing);

  const unnamed = rows.find((s) => /^(Voltage|Fan) ?#?\d+$/.test(s.name));
  $('x-note').textContent = !answer.available
    ? tr('The sensor reader is not running, so there are no measurements here.')
    : unnamed
      ? tr(
          "A name such as {0} is all that the board's chip says. What exactly is measured there is not known. The temperatures are in the list of heat sensors.",
          unnamed.name,
        )
      : '';
  $('x-list').replaceChildren(
    ...groups.map(([title, list]) =>
      el('div', {}, el('h3', { textContent: title }), el('ul', {}, ...list.map(boardSensor))),
    ),
  );
}

function boardSensor({ name, value, unit, hardware, min, max }) {
  const range =
    min !== max ? tr(', from {0} to {1}', boardValue(min, unit), boardValue(max, unit)) : '';
  return el(
    'li',
    {},
    el('span', { textContent: name }),
    el('b', { className: 'num', textContent: boardValue(value, unit) }),
    el('small', { textContent: hardware + range }),
  );
}

function boardValue(value, unit) {
  if (unit === 'RPM') return tr('{0} RPM', num(value));
  if (unit === '°C') return degrees(value, 1);
  if (unit === '%') return percent(value);
  return quantity(value, unit, unit === 'V' ? 3 : 1);
}
