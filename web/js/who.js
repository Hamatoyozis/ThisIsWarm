/* Who uses the CPU, the graphics card and the memory the most: now, today and this week. */

import { folderOfTwin, openProgram } from './programs.js';
import { cards, state } from './state.js';
import { $, chips, el } from './tools.js';
import { andList, megabytes, percent, span, tr, when } from './words.js';

const PARTS = {
  cpu: { title: tr('The CPU'), color: '--cpu', what: tr('CPU time') },
  gpu: { title: tr('The graphics card'), color: '--gpu', what: tr('graphics power') },
  ram: { title: tr('Memory'), color: '--ram', what: tr('memory') },
};
const PERIODS = [
  ['now', tr('Now')],
  ['today', tr('Today')],
  ['week', tr('7 days')],
];
const TONES = [100, 74, 56, 42, 32, 24]; // the colour of the first program, of the second...

let period = 'now';
let drawnAt = 0;

/** Every second, but drawn again only when the numbers of the last minute changed. */
export function refreshWho() {
  if (period !== 'now' || state.leaders?.ts === drawnAt) return;
  drawnAt = state.leaders?.ts;
  drawWho();
}

export function drawWho() {
  chips('o-when', PERIODS, period, (key) => {
    period = key;
    drawWho();
  });
  const isNow = period === 'now';
  const software = state.board?.software;
  const use = isNow ? state.leaders : software?.available ? software[period] : null;
  const box = $('o-list');
  if (!use?.available) {
    $('o-title').textContent = tr('Who uses the most');
    $('o-note').textContent = isNow
      ? tr('The first minute is still being measured.')
      : tr('Not enough was measured in this period yet.');
    box.replaceChildren();
    return;
  }
  const cardRests = isNow && (use.gpu[0]?.value ?? 0) < 1;
  $('o-title').textContent = headline(use, cardRests, isNow);
  $('o-note').textContent = isNow
    ? tr(
        'An average of the last minute.{0} A click on a program opens its details.',
        cardRests ? ` ${tr('The graphics card has almost nothing to do right now.')}` : '',
      )
    : tr(
        'Measured since {0}, for {1}. For the CPU and the graphics card: the part of each program in all the work that was done. For memory: the average while the program ran.',
        when(Date.parse(use.from)),
        span(use.measured_seconds),
      );

  const focused = document.activeElement?.closest?.('.lead')?.id;
  const columns = columnsOf(use, isNow);
  if (!cards().length) delete columns.gpu;
  box.style.setProperty('--n', Object.keys(columns).length);
  box.replaceChildren(...Object.entries(columns).map(([part, c]) => drawColumn(part, c, use)));
  if (focused) $(focused)?.focus({ preventScroll: true });
}

const sameName = (a, b) => a.name.toLowerCase() === b.name.toLowerCase();
const shortName = (name) => name.replace(/\.exe$/i, '');

/** "A uses the most CPU time and memory, B graphics power" */
function headline(use, cardRests, isNow) {
  const first = new Map();
  for (const part of ['cpu', 'gpu', 'ram']) {
    const program = use[part][0];
    if (!program || (part === 'gpu' && cardRests)) continue;
    const { key, hint } = program;
    if (!first.has(key)) first.set(key, { name: shortName(program.name), hint, uses: [] });
    first.get(key).uses.push(PARTS[part].what);
  }
  const programs = [...first.values()];
  return programs
    .map((program, i) => {
      const twin = programs.some((other) => other !== program && sameName(other, program));
      const hint = twin && program.hint ? ` (${program.hint})` : '';
      const name = program.name + hint;
      const uses = andList(program.uses);
      if (i) return `${name} ${uses}`;
      return isNow
        ? tr('{0} uses the most {1}', name, uses)
        : tr('{0} used the most {1}', name, uses);
    })
    .join(', ');
}

/**
 * A column: rows (the programs), size (the part of a program in the bar, in percent), text (its
 * number), more (a note beside its name), and sum ([number, what it is]) when it is known.
 */
function columnsOf({ cpu, gpu, ram, total, cpu_seconds }, isNow) {
  const { used, total: installed } = state.current?.memory ?? {};
  const share = (r) => r.value ?? r.share;
  const memory = (r) => r.value ?? r.average;
  return {
    cpu: {
      rows: cpu,
      size: share,
      text: (r) => percent(share(r), 1),
      more: (r) => {
        if (r.closed) return tr('already closed');
        return r.cpu_seconds == null ? null : tr('{0} of one core', span(r.cpu_seconds));
      },
      sum: isNow
        ? [percent(total.cpu), tr("of the CPU's capacity")]
        : [span(cpu_seconds), tr('of work, counted as one core')],
    },
    gpu: {
      rows: gpu,
      size: share,
      text: (r) => percent(share(r), 1),
      more: (r) =>
        r.average == null ? null : tr('{0} of the card on average', percent(r.average, 1)),
      sum: isNow ? [percent(total.gpu), tr("of the card's capacity")] : null,
    },
    ram: {
      rows: ram,
      size: (r) => (100 * memory(r)) / (installed?.value || 1),
      text: (r) => megabytes(memory(r)),
      more: (r) => (r.max == null ? null : tr('at most {0}', megabytes(r.max))),
      sum: used?.available
        ? [megabytes(used.value), tr('in use now of {0}', megabytes(installed.value))]
        : null,
    },
  };
}

function drawColumn(part, { rows, size, text, more, sum }, use) {
  const { title, color } = PARTS[part];
  const tone = (i) => `color-mix(in oklab, var(${color}) ${TONES[i]}%, var(--tube))`;
  const [number, what] = sum ?? [rows.length ? text(rows[0]) : '–', tr('The first program')];

  const bar = el(
    'div',
    {
      className: 'cap',
      role: 'img',
      ariaLabel: rows.map((r) => `${r.name} ${text(r)}`).join(', '),
    },
    ...rows.map((r, i) => el('i', { style: `width:${Math.max(0, size(r))}%;--c:${tone(i)}` })),
  );
  const program = (r, i) => {
    const hint = folderOfTwin(rows, r);
    const notes = [hint, more(r)].filter(Boolean).join(', ');
    return el(
      'button',
      {
        className: 'lead',
        type: 'button',
        id: `lead-${part}-${i}`,
        onclick: () => openProgram(r.key),
      },
      el('i', { style: `--c:${tone(i)}` }),
      el(
        'span',
        {},
        el('span', { textContent: r.name }),
        notes ? el('small', { textContent: ` ${notes}` }) : null,
      ),
      el('b', { textContent: text(r) }),
    );
  };
  const nothing =
    part === 'gpu' && use.gpu_reason
      ? tr('Windows did not say who uses the graphics card.')
      : tr('No program used it.');
  const rest = part === 'cpu' ? (use.total?.cpu_rest ?? use.cpu_rest_share) : 0;

  return el(
    'div',
    {},
    el('h3', { textContent: title }),
    el('span', { className: 'sum' }, number, el('small', { textContent: what })),
    bar,
    el(
      'div',
      { style: 'margin-top:10px' },
      ...(rows.length ? rows.map(program) : [el('p', { className: 'soft', textContent: nothing })]),
    ),
    rest >= 1
      ? el('p', {
          className: 'small',
          textContent: tr(
            'Another {0}: programs that opened and closed within seconds, and interrupts of the hardware.',
            percent(rest, 1),
          ),
        })
      : null,
  );
}
