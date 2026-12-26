/* Every program that runs: what it uses, who made it, and a button that asks to close it. */

import { run } from './actions.js';
import { page, state } from './state.js';
import { $, chips, el, objects, toggle } from './tools.js';
import { andList, megabytes, num, percent, quantity, signed, tr, when } from './words.js';

export const SIGNATURE = {
  none: tr('No signature'),
  invalid: tr('The signature is not valid'),
  unreadable: tr('The file could not be read'),
};
const PLACE = {
  temp: tr('Runs from a temporary folder'),
  downloads: tr('Runs from the downloads folder'),
};
const COLUMNS = [
  ['cpu', tr('CPU')],
  ['gpu', tr('Graphics card')],
  ['ram', tr('Memory')],
];
const SORT = { cpu: (p) => p.cpu, gpu: (p) => p.gpu, ram: (p) => p.ram_mb };
const FEW = 12; // how many are shown before "show all"

let sortBy = 'cpu';
let filter = 'all';
let count = FEW;
let opened = null; // the key of the program whose details are open

const isOdd = ({ signature, place }) =>
  signature === 'none' || signature === 'invalid' || Boolean(place);

/** Two programs of the same name in one list are told apart by their folder. */
export function folderOfTwin(rows, program) {
  const name = (p) => p.name.toLowerCase().replace('.exe', '');
  const twin = rows.some((other) => other !== program && name(other) === name(program));
  return twin && program.hint ? program.hint : null;
}

/** Shows one program with its details, from another part of the page. */
export function openProgram(key) {
  filter = 'all';
  $('p-find').value = '';
  opened = key;
  drawPrograms();
  const row = document.querySelector('#p-list .on');
  if (!row) {
    $('p-note').textContent = tr('This program is not running now.');
    $('programs').scrollIntoView();
    return;
  }
  row.scrollIntoView({ block: 'center' });
  row.querySelector('button').focus({ preventScroll: true });
}

export function searchPrograms() {
  count = FEW;
  opened = null;
  drawPrograms();
}

export function drawPrograms() {
  const software = state.board?.software;
  $('p-all').hidden = true;
  $('p-find').hidden = !software?.available;
  if (!software?.available) {
    $('p-title').textContent = tr('Every program that runs');
    $('p-note').textContent = tr('Reading the programs…');
    $('p-list').replaceChildren();
    $('p-only').replaceChildren();
    return;
  }
  const all = objects(software.programs);
  const processes = all.reduce((sum, p) => sum + p.processes, 0);
  $('p-title').textContent = tr(
    '{0} programs are running now, in {1} processes',
    all.length,
    num(processes),
  );
  $('p-note').textContent = [
    software.learning &&
      tr(
        'Programs are followed since {0}. After a day, new ones will be marked here.',
        when(Date.parse(software.known_since)),
      ),
    software.files_waiting > 5 &&
      tr('The signatures of {0} files are still to be checked.', software.files_waiting),
  ]
    .filter(Boolean)
    .join(' ');
  drawFilters(all, software.learning);

  const found = all.filter((p) => passes(p) && matches(p)).sort(bySize);
  const visible = found.slice(0, Math.max(count, found.findIndex((p) => p.key === opened) + 1));
  drawTable(visible, software);
  drawClosing();
  if (found.length > FEW) drawShowAll(found.length);
}

function drawFilters(all, learning) {
  const choices = [
    ['all', tr('Everything')],
    ['mine', tr('Not by Microsoft, {0}', all.filter((p) => !p.microsoft).length)],
    ['odd', tr('Unsigned or from a temporary folder, {0}', all.filter(isOdd).length)],
  ];
  if (!learning)
    choices.push(['new', tr('New in the last day, {0}', all.filter((p) => p.new).length)]);
  chips('p-only', choices, filter, (key) => {
    filter = key;
    count = FEW;
    drawPrograms();
  });
}

function passes(program) {
  if (filter === 'mine') return !program.microsoft;
  if (filter === 'odd') return isOdd(program);
  return filter === 'all' || program.new;
}

function matches({ name, exe, signer, company, path }) {
  const text = $('p-find').value.trim().toLowerCase();
  return !text || [name, exe, signer, company, path].some((v) => v?.toLowerCase().includes(text));
}

const bySize = (a, b) => SORT[sortBy](b) - SORT[sortBy](a) || b.ram_mb - a.ram_mb;

function drawShowAll(total) {
  const button = $('p-all');
  const showsAll = count >= total;
  button.hidden = false;
  button.textContent = showsAll ? tr('Show the first 12') : tr('Show all {0} programs', total);
  button.onclick = () => {
    count = showsAll ? FEW : Infinity;
    drawPrograms();
  };
}

/* ---- the table ---- */

const openButton = (key) => document.querySelector(`#p-list .open[data-key="${CSS.escape(key)}"]`);

function drawTable(programs, software) {
  // the table is drawn again every half a minute, and the keyboard has to stay where it was
  const focused = document.activeElement;
  const focusedProgram = focused?.closest?.('#p-list .open')?.dataset.key;
  const focusedClose = focused?.id === 'p-stop';

  const body = programs.flatMap((program) => {
    const row = programRow(program, programs);
    if (program.key !== opened) return [row];
    const details = el('td', { colSpan: COLUMNS.length + 1 }, programDetails(program, software));
    return [row, el('tr', { className: 'd' }, details)];
  });
  if (!programs.length) {
    const text = tr('No program fits the search.');
    const cell = { colSpan: COLUMNS.length + 1, className: 'soft', textContent: text };
    body.push(el('tr', {}, el('td', cell)));
  }
  $('p-list').replaceChildren(tableTop(), el('tbody', {}, ...body));

  if (focusedProgram) openButton(focusedProgram)?.focus({ preventScroll: true });
  if (focusedClose) $('p-stop')?.focus({ preventScroll: true });
}

function tableTop() {
  const name = el('button', {
    type: 'button',
    disabled: true,
    style: 'cursor:default',
    textContent: tr('Program'),
  });
  const sorts = COLUMNS.map(([key, text]) => {
    const id = `ps-${key}`;
    const onclick = () => {
      sortBy = key;
      drawPrograms();
      $(id).focus();
    };
    const props = { id, textContent: text, title: tr('Sort by the column'), onclick };
    return el('th', { scope: 'col' }, toggle(sortBy === key, props));
  });
  return el('thead', {}, el('tr', {}, el('th', { scope: 'col' }, name), ...sorts));
}

function programRow(program, programs) {
  const { key, name, cpu, gpu, ram_mb } = program;
  const isOpen = key === opened;
  const maker = [makerOf(program), folderOfTwin(programs, program)].filter(Boolean);
  const button = el(
    'button',
    {
      className: 'open',
      type: 'button',
      onclick: () => {
        opened = isOpen ? null : key;
        drawPrograms();
        openButton(key)?.focus({ preventScroll: true });
      },
    },
    el('strong', { textContent: name }),
    el('small', {}, maker.join(', '), ...tagsOf(program).flatMap((tag) => [' ', tag])),
  );
  button.dataset.key = key;
  button.setAttribute('aria-expanded', isOpen);
  return el(
    'tr',
    { className: isOpen ? 'p on' : 'p' },
    el('td', {}, button),
    el('td', { textContent: percent(cpu, 1) }),
    el('td', { textContent: percent(gpu, 1) }),
    el('td', { textContent: megabytes(ram_mb) }),
  );
}

function makerOf({ microsoft, signer, company, signature }) {
  if (microsoft) return 'Microsoft';
  if (signer ?? company) return signer ?? company;
  return signature === 'not checked yet'
    ? tr('The signature is not checked yet')
    : tr('Unknown maker');
}

/** Short words beside a name. The ones that deserve a look get a colour. */
function tagsOf(program) {
  const tag = (text, bad) =>
    el('span', { className: bad ? 'tag no' : 'tag', textContent: `${text} ` });
  const growth = program.ram_growth_mb;
  return [
    program.new && tag(tr('New here')),
    SIGNATURE[program.signature] && tag(SIGNATURE[program.signature], true),
    program.place && tag(PLACE[program.place], true),
    growth > 1000 && tag(tr('Its memory grew by {0} in 6 hours', megabytes(growth)), true),
    program.startup.length && tag(tr('Starts with Windows')),
  ].filter(Boolean);
}

/* ---- the details of one program ---- */

function programDetails(program, software) {
  const path = el('span', {
    textContent: program.path ?? tr('A part of the Windows kernel, with no file'),
  });
  const known = program.first_seen && !software.learning;
  const rows = [
    [tr('File'), path],
    [tr('Who made it'), signatureInWords(program)],
    [tr('Running since'), runningInWords(program)],
    [tr('Memory'), memoryInWords(program)],
    [tr('Reading and writing'), trafficInWords(program)],
    [tr('Services'), servicesInWords(program)],
    [tr('Startup'), startupInWords(program)],
    [tr('First seen here'), known ? when(program.first_seen) : null],
  ].filter(([, value]) => value != null);
  return el(
    'div',
    { className: 'more' },
    el(
      'dl',
      {},
      ...rows.flatMap(([name, value]) => [el('dt', { textContent: name }), el('dd', {}, value)]),
    ),
    program.close === undefined ? null : closeBox(program),
  );
}

function signatureInWords({ signature, signer, company }) {
  switch (signature) {
    case 'windows':
      return tr('Windows itself');
    case 'valid':
      return tr('{0}, and the signature is valid', signer);
    case 'invalid':
      return tr('There is a signature, and Windows does not accept it');
    case 'none':
      return tr(
        'There is no signature, so nothing proves who made it{0}. Many open source programs are not signed',
        company ? tr('. The file says {0}', company) : '',
      );
    default:
      return tr('The signature is not checked yet');
  }
}

function runningInWords({ started, processes, window }) {
  if (!started) return null;
  const count = processes === 1 ? tr('One process') : tr('{0} processes', num(processes));
  const place = window ? tr(', with an open window') : tr(', in the background');
  return `${when(started)}, ${count}${place}`;
}

function memoryInWords({ ram_mb, gpu_memory_mb, ram_growth_mb }) {
  const card = gpu_memory_mb
    ? tr(', and another {0} on the graphics card', megabytes(gpu_memory_mb))
    : '';
  const growth =
    ram_growth_mb == null
      ? ''
      : tr('. Compared with 6 hours ago: {0}', `${signed(ram_growth_mb)} MB`);
  return megabytes(ram_mb) + card + growth;
}

function trafficInWords({ read_kbs, written_kbs }) {
  if (!(read_kbs + written_kbs)) return null;
  return tr(
    'Reads {0} and writes {1} a second, files and transfers between processes together',
    quantity(read_kbs / 1000, 'MB', 1),
    quantity(written_kbs / 1000, 'MB', 1),
  );
}

function servicesInWords({ services }) {
  if (!services.length) return null;
  const more = services.length - 14;
  const names = services.slice(0, 14).join(', ');
  return more > 0 ? `${names} ${tr('and {0} more', more)}` : names;
}

function startupInWords({ startup }) {
  if (!startup.length) return tr('Not among the programs that start with Windows');
  return tr('Starts with Windows, by {0}', andList([...new Set(startup)]));
}

/* ---- closing: the page only asks. The question itself opens on the screen of the computer, and
   only a click there closes anything. ---- */

const HOW_TO_CLOSE = tr("A question will open on the PC's screen. Only a click there closes it.");
let drawnClosing = '';

/** program.close says why the program cannot be closed from here, or is null when it can. */
function closeBox(program) {
  const button = el('button', {
    className: 'do',
    type: 'button',
    id: 'p-stop',
    textContent: tr('Close the program'),
    onclick: () => askToClose(program),
  });
  const words = program.close
    ? tr('It cannot be closed from here: {0}.', program.close)
    : HOW_TO_CLOSE;
  return el(
    'div',
    { className: 'end' },
    program.close ? null : button,
    el('p', { id: 'p-stop-say', textContent: words }),
  );
}

async function askToClose(program) {
  if (state.closing?.busy) return;
  drawnClosing = '';
  if (await run('close_program', { program: program.key }, 'p-stop-say', '')) drawClosing();
}

/** Follows the question that is open on the screen, every second. */
export function drawClosing() {
  const { closing } = state;
  const box = $('p-did');
  const text = closing ? `${closing.name}: ${closing.say}` : '';
  box.hidden = !closing;
  if (box.textContent !== text) box.textContent = text; // only a change is read out loud

  const button = $('p-stop');
  if (button) {
    button.setAttribute('aria-disabled', Boolean(closing?.busy));
    if (closing) $('p-stop-say').textContent = closingInWords(closing);
  }
  const now = closing ? `${closing.id} ${closing.busy}` : '';
  if (drawnClosing === now) return;
  const ended = drawnClosing && closing && !closing.busy;
  drawnClosing = now;
  if (ended) page.load(); // the program may be gone
}

function closingInWords({ key, busy, say, name }) {
  if (key === opened) return say;
  return busy ? tr('{0} has to be finished first.', name) : HOW_TO_CLOSE;
}
