/* A thermometer for every core. They follow the chosen moment, as the model does.
   A CPU that gives one temperature for the whole chip (AMD Ryzen) gets columns of load instead. */

import { gradient, theme } from './colors.js';
import { showSection } from './now.js';
import { choice, colorOf, pick, state, valueOf } from './state.js';
import { $, clamp, el } from './tools.js';
import { degrees, num, percent, tr, when } from './words.js';

const LOW = 25; // the bottom of a column, in °C

export function drawCores() {
  const { current } = state;
  if (!current?.available) return;
  const { cores, tj_max, temp_max } = current.cpu;
  const { rows } = cores;
  const cpu = {
    rows,
    hasHeat: cores.temperatures !== false,
    hasOneHeat: temp_max.available,
    limit: tj_max.available ? tj_max.value : null,
  };
  const top = cpu.limit ?? 100;
  const height = (t) => (t == null ? 0 : clamp(((t - LOW) / (top - LOW)) * 100, 0, 100));

  showSection('cores', rows.length > 0);
  const box = $('tubes');
  const kind = `${rows.length} ${cpu.hasHeat}`;
  if (box.dataset.kind !== kind) {
    box.dataset.kind = kind;
    buildColumns(box, cpu);
  }
  box.style.setProperty('--iron', gradient(theme.heat, 'to top', LOW, top));
  rows.forEach((core, i) => {
    const column = box.children[i];
    if (cpu.hasHeat) drawHeat(column, core, `c${i}`, height);
    else drawLoad(column, core);
    column.lastElementChild.textContent = tr('Core {0}', core.label);
  });

  const limit =
    cpu.limit != null && tr("The CPU's limit ({0}): {1}", 'Tj. Max', degrees(cpu.limit));
  if (rows.length && cpu.hasHeat) {
    box.lastElementChild.firstElementChild.textContent =
      limit || tr('A scale up to 100°; the limit is not available');
  }
  $('key').textContent = explanation(cpu, limit);
}

/** The columns are built once, and then only their numbers change. */
function buildColumns(box, { rows, hasHeat }) {
  const count = rows.length;
  const classes = ['tubes', count > 16 && 'many', count > 10 && 'wrap', !hasHeat && 'load'];
  box.className = classes.filter(Boolean).join(' ');
  // how many stand in one row, on a wide screen and on a narrow one
  box.style.setProperty('--n', count > 16 && count < 25 ? 12 : Math.min(count, 16));
  box.style.setProperty('--m', count <= 10 ? count : count > 32 ? 8 : 6);

  const columns = rows.map((_, i) => {
    const click = hasHeat ? { type: 'button', id: `h-c${i}`, onclick: () => pick(`c${i}`) } : {};
    return el(
      hasHeat ? 'button' : 'div',
      { className: 'tube', ...click },
      el(
        'span',
        { className: 'glass' },
        el('span', { className: 'fill' }),
        el('span', { className: 'tick max' }),
        el('span', { className: 'tick min' }),
      ),
      el('b'),
      el('small'),
      el('small'),
    );
  });
  const limit = count && hasHeat ? el('div', { className: 'limit' }, el('span')) : null;
  box.replaceChildren(...columns, ...(limit ? [limit] : []));
}

const clockOf = (core) => (core.clock == null ? '–' : `${num(core.clock / 1000, 1)} GHz`);
const orMissing = (value, write) => (value == null ? tr('Not available') : write(value));

function drawLoad(column, core) {
  const [glass, big, under] = column.children;
  const now = choice.step == null;
  const load = now ? core.load : null;
  glass.children[0].style.height = `${load ?? 0}%`;
  big.textContent = load == null ? '–' : `${load}%`;
  under.textContent = now ? clockOf(core) : '–';
  column.title = tr(
    'Core {0}: load {1}, {2}',
    core.label,
    orMissing(core.load, percent),
    clockOf(core),
  );
}

function drawHeat(column, core, id, height) {
  const [glass, big, under] = column.children;
  const [fill, highest, lowest] = glass.children;
  const now = choice.step == null;
  const value = now ? core.temp : valueOf(id);
  fill.style.height = `${height(value)}%`;
  highest.style.bottom = `calc(${height(core.max)}% - 2px)`;
  lowest.style.bottom = `${height(core.min)}%`;
  big.textContent = value == null ? '–' : `${num(value)}°`;
  under.textContent = core.load == null || !now ? '–' : `${core.load}%`;

  const hasLine = choice.lines.includes(id) && Boolean(state.heat);
  column.setAttribute('aria-pressed', hasLine);
  if (hasLine) column.style.setProperty('--c', colorOf(id));
  column.title = tr(
    'Core {0}: now {1}, minimum {2}, average {3}, maximum {4}, load {5}, {6}',
    core.label,
    orMissing(core.temp, degrees),
    degrees(core.min),
    degrees(core.avg, 1),
    degrees(core.max),
    percent(core.load),
    clockOf(core),
  );
}

function explanation({ rows, hasHeat, hasOneHeat }, limit) {
  if (!rows.length) return '';
  if (hasHeat) {
    const text = tr(
      'The height is the temperature above {0}. The wide line is the maximum and the short line is the minimum since {1}. Below: temperature, load and the name of the core.',
      degrees(LOW),
      when(Date.parse(state.current.statistics_since)),
    );
    // with many cores there is no room for the words beside the columns
    return limit && rows.length > 16 ? `${text} ${limit}` : text;
  }
  return hasOneHeat
    ? tr(
        'This CPU gives one temperature for the whole chip, not one for each core. The height is the load of the core, and its clock is below it.',
      )
    : tr('The height is the load of the core, and its clock is below it.');
}
