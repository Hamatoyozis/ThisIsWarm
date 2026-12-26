/* Windows' own protections, free space, and how much data went in and out. */

import { state } from './state.js';
import { $, el, soft } from './tools.js';
import { andList, DAY, day, num, quantity, tr, when } from './words.js';

export function drawSystem() {
  const system = state.board?.system;
  drawProtections(system?.security);
  drawDrives(system);
  drawDataUse(system);
}

/* ---- protections ---- */

const LONG_AGO = 10000; // days; Windows answers with a huge number when it never happened

function daysAgo(days) {
  if (days === 0) return tr('today');
  return days === 1 ? tr('yesterday') : tr('{0} days ago', days);
}

function drawProtections(security) {
  $('s-time').textContent = !security
    ? tr('Shown only live.')
    : !security.available
      ? tr('The first check is not done yet.')
      : tr(
          'Checked on {0}. This checks settings, it is not a virus scan.',
          when(Date.parse(security.checked)),
        );
  $('s-list').replaceChildren(...(security?.available ? protections(security) : []));
}

/** null when Windows did not say, and no part is known to be off. */
function isOnEverywhere(networks) {
  if (networks.includes(false)) return false;
  return networks.length && !networks.includes(null) ? true : null;
}

/** Another product may look after what is off in Windows. Only its own window can tell. */
function others({ antivirus }) {
  const names = [antivirus ?? []].flat().filter((name) => !name.includes('Defender'));
  return names.length ? tr('Also registered in Windows: {0}', andList(names)) : '';
}

/** good: true, false, or null when Windows did not say. */
function protection(name, good, text, note) {
  const known = good != null;
  return el(
    'div',
    {},
    el('dt', { textContent: name }),
    el(
      'dd',
      { style: 'font-size:18px' },
      el('span', {
        className: !known ? 'na' : good ? 'ok' : 'no',
        textContent: known ? text : tr('Not available'),
      }),
      note ? el('small', { textContent: note }) : null,
    ),
  );
}

function protections(security) {
  const { uac, windows, restart_pending, remote_desktop } = security;
  const defender = security.defender ?? {};
  const firewall = Object.values(security.firewall ?? {});
  const updates = security.updates ?? {};
  const updateAge = updates.last_on
    ? Math.floor((Date.now() - Date.parse(updates.last_on)) / DAY)
    : null;
  const scan = (days) => (days == null || days > LONG_AGO ? tr('not recorded') : daysAgo(days));
  const build = `${windows.release}, ${windows.build}`;

  return [
    protection(
      'Defender',
      defender.error ? null : Boolean(defender.on && defender.realtime),
      defender.realtime ? tr('Protects in real time') : tr('The protection is off'),
      defender.error
        ? ''
        : tr(
            'Threat definitions updated {0}. Quick scan: {1}. Full scan: {2}.',
            daysAgo(defender.signature_age_days),
            scan(defender.quick_scan_age_days),
            scan(defender.full_scan_age_days),
          ),
    ),
    protection(
      tr('Firewall'),
      isOnEverywhere(firewall),
      firewall.every(Boolean) ? tr('On for every network') : tr('Off for some networks'),
      firewall.includes(false) ? others(security) : '',
    ),
    protection(
      tr('Windows updates'),
      updateAge == null ? null : updateAge <= 45,
      daysAgo(updateAge),
      updates.last ? updates.last + (restart_pending ? tr(', waiting for a restart') : '') : '',
    ),
    protection(tr('Administrator approval'), uac, uac ? tr('On') : tr('Off')),
    protection(
      tr('Remote desktop'),
      remote_desktop == null ? null : !remote_desktop,
      remote_desktop ? tr('Open') : tr('Closed'),
    ),
    protection(
      tr('Version'),
      windows.major >= 11,
      `Windows ${windows.major}`,
      build + (windows.major < 11 ? tr('. Regular support ended in October 2025') : ''),
    ),
  ];
}

/* ---- drives ---- */

function drawDrives(system) {
  const drives = system?.volumes?.rows ?? [];
  $('v-list').replaceChildren(
    ...(drives.length
      ? drives.map(drive)
      : [soft(system ? tr('Not checked yet.') : tr('Shown only live.'))]),
  );
}

function drive({ drive: name, free_gb, total_gb, free_percent }) {
  const used = 100 - free_percent;
  return el(
    'div',
    { style: 'margin-bottom:16px' },
    el(
      'div',
      {},
      el('b', { textContent: name }),
      ` ${tr('{0} free of {1}', quantity(free_gb, 'GB'), quantity(total_gb, 'GB'))}`,
    ),
    el(
      'div',
      { className: free_percent <= 10 ? 'meter low' : 'meter' },
      el('i', { style: `width:${used}%` }),
    ),
    soft(tr('{0}% used', num(used)), 'small'),
  );
}

/* ---- data in and out ---- */

const gigabytes = (bytes) => quantity(bytes / 1e9, 'GB', bytes < 1e10 ? 1 : 0);
/** 2026-03-09 -> 9 Mar */
const shortDate = (date) => day(`${date}T00:00`);

function drawDataUse(system) {
  const use = system?.data_use;
  const days = (use?.days ?? []).map(([date, down, up]) => ({ date, down, up }));
  if (!days.length) {
    const text = system ? tr('The first check is not done yet.') : tr('Shown only live.');
    $('u-title').textContent = tr('Data use');
    $('u-legend').replaceChildren();
    $('u-days').replaceChildren(
      el('p', { className: 'soft', style: 'padding:20px 0', textContent: text }),
    );
    $('u-top').replaceChildren(soft(system ? '' : text));
    return;
  }
  const sum = (key) => days.reduce((total, d) => total + d[key], 0);
  $('u-title').textContent = tr('{0} in {1} days', gigabytes(sum('down') + sum('up')), days.length);
  $('u-legend').replaceChildren(
    el('span', {
      textContent: tr('Received {0}', gigabytes(sum('down'))),
      style: '--c:var(--cpu)',
    }),
    el('span', { textContent: tr('Sent {0}', gigabytes(sum('up'))), style: '--c:var(--gpu)' }),
  );
  drawDays(days);
  drawWhoUsedData(use.programs);
}

function drawDays(days) {
  const today = days.at(-1);
  const most = Math.max(...days.map((d) => d.down + d.up));
  const describe = ({ date, down, up }, name = shortDate(date)) =>
    tr('{0}: received {1}, sent {2}', name, gigabytes(down), gigabytes(up));
  const say = (d) => {
    $('u-say').textContent = describe(d, d === today ? tr('Today') : undefined);
  };
  const bar = (d) => {
    const height = (value) => `height:${(value / most) * 100}%`;
    const button = el(
      'button',
      { type: 'button', onmouseenter: () => say(d), onfocus: () => say(d) },
      el('i', { style: `${height(d.up)};background:var(--gpu)` }),
      el('i', { style: `${height(d.down)};background:var(--cpu);border-radius:0` }),
    );
    button.setAttribute('aria-label', describe(d));
    return button;
  };
  $('u-days').replaceChildren(
    el('div', { className: 'days' }, ...days.map(bar)),
    el(
      'div',
      { className: 'axis' },
      el('span', { textContent: shortDate(days[0].date) }),
      el('span', {
        textContent: tr('The highest day: {0}', gigabytes(most)),
      }),
      el('span', { textContent: tr('today') }),
    ),
  );
  say(today);
}

function drawWhoUsedData(programs) {
  if (!programs) {
    $('u-top').replaceChildren(soft(tr('Not checked yet.')));
    return;
  }
  const top = programs.slice(0, 8).map((p) => ({ ...p, all: p.down + p.up }));
  const most = Math.max(1, ...top.map((p) => p.all));
  $('u-top').replaceChildren(
    ...top.map(({ name, down, up, all }) =>
      el(
        'div',
        { className: 'bar', title: tr('received {0}, sent {1}', gigabytes(down), gigabytes(up)) },
        el('span', { textContent: name === '?' ? tr('No name') : name }),
        el(
          'div',
          {},
          el('i', { style: `width:${(all / most) * 70}%` }),
          el('span', { className: 'num', textContent: `${num(all / 1e9, 1)} GB` }),
        ),
      ),
    ),
  );
}
