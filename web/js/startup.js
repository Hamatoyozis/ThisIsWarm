/* What starts with the PC: drivers, services, programs and tasks, and who made them. */

import { run } from './actions.js';
import { SIGNATURE } from './programs.js';
import { state } from './state.js';
import { $, chips, el, objects, toggle } from './tools.js';
import { locale, num, tr, when } from './words.js';

const STAGES = {
  kernel: {
    name: tr('With the kernel'),
    note: tr('Drivers, before Windows is even shown'),
  },
  system: {
    name: tr('Before signing in'),
    note: tr('Services and drivers, even when nobody signs in'),
  },
  signin: {
    name: tr('At sign-in'),
    note: tr('Programs and tasks, after signing in'),
  },
};
const RIGHTS = {
  user: tr('Regular rights'),
  admin: tr('Administrator, without a question'),
  limited: tr('A service with limited rights'),
  system: tr('System rights'),
  kernel: tr('Inside the Windows kernel'),
};

let stage = null; // one of STAGES, or all of them
let list = 'on'; // which list is shown
let openedSettings = false;

const isOdd = ({ on, signature, file_exists }) =>
  on && (signature === 'none' || signature === 'invalid' || file_exists === false);
const isStrong = (item) => item.stage !== 'kernel' && ['admin', 'system'].includes(item.rights);
const whatIsOdd = ({ file_exists, signature }) =>
  file_exists === false ? tr('The file is missing') : SIGNATURE[signature];

export function drawStartup() {
  const { software } = state.board ?? {};
  const startup = software?.available ? software.startup : null;
  if (!startup?.available) {
    for (const id of ['b-stages', 'b-only', 'b-list']) $(id).replaceChildren();
    $('b-title').textContent = tr('What starts with the PC');
    $('b-say').textContent = tr('The first check is not done yet.');
    $('b-note').textContent = '';
    return;
  }
  const all = objects(startup);
  const mine = all.filter((item) => item.on && item.microsoft === false);
  const lists = {
    on: mine,
    strong: mine.filter(isStrong),
    odd: mine.filter(isOdd),
    new: all.filter((item) => item.new),
    off: all.filter((item) => !item.on),
  };
  // Microsoft's own come as short rows: they are counted, and listed by name only
  const microsoft = startup.microsoft
    .map(([title, , itemStage, on]) => ({ title, stage: itemStage, on }))
    .filter((item) => item.on);

  $('b-title').textContent = tr(
    '{0} things may start with the PC, beside those of Microsoft',
    mine.length,
  );
  $('b-say').textContent = summary(lists, microsoft.length);
  if (!openedSettings) $('b-note').textContent = note(startup);
  drawStages(mine);
  chips('b-only', choices(lists), list, (key) => {
    list = key;
    drawStartup();
  });
  const ofStage = (item) => !stage || item.stage === stage;
  $('b-list').replaceChildren(
    ...(list === 'ms'
      ? [microsoftNames(microsoft.filter(ofStage))]
      : rows(lists[list].filter(ofStage))),
  );
}

function summary({ strong, odd, off }, microsoft) {
  const text = tr(
    'Another {0} are by Microsoft. {1} of those that may start get administrator or system rights without a question. {2} others are listed and off.',
    microsoft,
    strong.length,
    off.length,
  );
  if (!odd.length) return text;
  const names = odd.slice(0, 3).map((item) => `${item.title} (${whatIsOdd(item)})`);
  return `${text} ${tr('Worth checking: {0}.', names.join(', '))}`;
}

function note({ checked, counts }) {
  const waiting = counts.not_checked_yet
    ? ` ${tr('The signatures of {0} files are still to be checked.', counts.not_checked_yet)}`
    : '';
  return tr(
    'Checked on {0}.{1} This page only shows them; changes are made in the Windows settings. Tasks that only an administrator can see are not listed.',
    when(Date.parse(checked)),
    waiting,
  );
}

const choices = (lists) => [
  ['on', tr('May start')],
  ['strong', tr('With administrator or system rights')],
  ['odd', tr('Needs a look, {0}', lists.odd.length)],
  ['new', tr('New this week, {0}', lists.new.length)],
  ['off', tr('Off, {0}', lists.off.length)],
  ['ms', tr('By Microsoft')],
];

function drawStages(items) {
  const buttons = Object.entries(STAGES).map(([key, { name, note: explained }]) => {
    const id = `bs-${key}`;
    const onclick = () => {
      stage = stage === key ? null : key;
      drawStartup();
      $(id).focus({ preventScroll: true });
    };
    return toggle(
      stage === key,
      { id, onclick },
      el('b', { textContent: num(items.filter((item) => item.stage === key).length) }),
      el('strong', { textContent: name }),
      el('small', { textContent: explained }),
    );
  });
  $('b-stages').replaceChildren(...buttons);
}

function microsoftNames(items) {
  const place = stage ? `, ${STAGES[stage].name}` : '';
  return el(
    'li',
    { style: 'display:block' },
    el('p', {
      className: 'soft',
      textContent: tr('{0} things by Microsoft that may start{1}:', items.length, place),
    }),
    el('p', {
      className: 'small',
      style: 'margin-top:8px',
      textContent: items.map((item) => item.title).join(', '),
    }),
  );
}

function rows(items) {
  if (items.length) return items.map(startupRow);
  const text =
    list === 'new'
      ? tr('Nothing new was added to the startup since the monitor began to follow it.')
      : tr('There is nothing here.');
  return [el('li', { style: 'display:block', className: 'soft', textContent: text })];
}

function startupRow(item) {
  const file = item.path ? item.path.split('\\').pop() : item.name === item.title ? '' : item.name;
  const kind =
    `${item.kind_name}, ${STAGES[item.stage].name}` +
    (item.delayed ? tr(', with a delay') : '') +
    (item.once ? tr(', only once') : '');
  return el(
    'li',
    { className: item.on ? '' : 'off' },
    el(
      'div',
      {},
      el('h3', { textContent: item.title }),
      el(
        'small',
        {},
        el('span', { textContent: file }),
        isOdd(item)
          ? el('span', { className: 'tag no', textContent: ` ${whatIsOdd(item)}` })
          : null,
        item.new ? el('span', { className: 'tag', textContent: ` ${tr('new')}` }) : null,
      ),
    ),
    el('div', {}, el('small', { textContent: maker(item) }), el('small', { textContent: kind })),
    el(
      'div',
      {},
      el('small', { textContent: RIGHTS[item.rights] }),
      el('small', { textContent: status(item) }),
    ),
  );
}

function maker({ signer, company, kind }) {
  if (signer) {
    // Microsoft signs the drivers that it checked for others
    const checked = /Hardware Compatibility/.test(signer) && company;
    return checked ? tr('{0}, checked by Microsoft', company) : signer;
  }
  if (!company) return tr('Unknown maker');
  return company + (kind === 'app' ? '' : tr(', as the file says'));
}

function status({ on, off_since, running }) {
  if (on) return running ? tr('Running now') : tr('Not running now');
  if (!off_since) return tr('Off');
  return tr('Off since {0}', new Date(off_since).toLocaleDateString(locale));
}

export function openStartupSettings() {
  openedSettings = true;
  const done = tr(
    'The startup settings opened on the PC. That is where programs are turned on and off.',
  );
  run('open_window', { window: 'startup_apps' }, 'b-note', done);
}
