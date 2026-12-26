/* One measurement against another: which sensors differ, and whether the load was the same.
   Only words and numbers here, nothing of the page. measurement.js draws them. */

import { sensorOf, sensors, state } from './state.js';
import { andList, num, quantity, span, tr } from './words.js';

export const REAL = 2; // degrees; less than that is within the usual noise

/** Two powers count as the same when they are this close, in watts or as a part of the larger. */
const CLOSE_W = 3;
const CLOSE_PART = 0.1;
const isSame = (a, b) => Math.abs(a - b) <= Math.max(CLOSE_W, CLOSE_PART * Math.max(a, b));

const LONGER = 2; // times; a longer measurement also warms up what is slow
const NAMES = 4; // how many sensors a sentence may name

const POWERS = [
  ['cpu_power', tr('the CPU')],
  ['gpu_power', tr('the graphics card')],
];

/** A sensor that is gone since the measurement still has the name that was kept with it. */
export const nameOf = (id, heat) => sensorOf(id)?.name ?? heat?.names?.[id] ?? id;

/** The sensors of a measurement in the order of the page, and after them the ones that are gone. */
export function sensorsOf(...heats) {
  const order = (id) => {
    const at = sensors().findIndex((s) => s.id === id);
    return at < 0 ? Infinity : at;
  };
  const ids = [...new Set(heats.flatMap((heat) => Object.keys(heat.sensors)))];
  return ids.sort((a, b) => (order(a) === order(b) ? 0 : order(a) - order(b)));
}

/* ---- the load ---- */

/** The average power, or null when it was not measured for most of the time. */
function powerOf({ load }, key) {
  const row = load[key];
  return row?.avg != null && (row.percent_measured ?? 100) >= 50 ? row.avg : null;
}

/** The power of a graphics card counts where there is one. The power of the CPU has in it the
    graphics that are inside the CPU. */
function hasCard({ sensors: found, load }) {
  if (state.current?.gpu?.integrated) return false;
  return Boolean(
    load.gpu_power || load.gpu_load || Object.keys(found).some((id) => /^gpu/.test(id)),
  );
}

const powersFor = (...heats) =>
  POWERS.filter(([key]) => key !== 'gpu_power' || heats.some(hasCard));

/** Heat follows the load, so what changed in a measurement is always told together with it. */
export function loadInWords(heat) {
  const { load } = heat;
  const all = powersFor(heat).map(([key, name]) => {
    const avg = powerOf(heat, key);
    return { name, before: load[key]?.before ?? null, avg };
  });
  const known = all.filter(({ before, avg }) => before != null && avg != null);
  const missing = all.filter((row) => !known.includes(row)).map(({ name }) => name);
  if (!known.length) {
    return tr(
      'The power was not measured, so it is not known how much of the change in heat comes from the load.',
    );
  }
  const watts = known.map(({ name, before, avg }) =>
    tr(
      '{0} {1} before and {2} on average during the measurement',
      name,
      quantity(before, 'W'),
      quantity(avg, 'W'),
    ),
  );
  const parts = [tr('The power: {0}.', watts.join(', '))];
  if (known.some(({ before, avg }) => !isSame(before, avg))) {
    parts.push(
      tr(
        'The load changed, so part of the change in heat is expected and says nothing by itself about the cooling.',
      ),
    );
  } else if (!missing.length) parts.push(tr('The load hardly changed.'));
  if (missing.length) parts.push(tr('The power of {0} is not known.', andList(missing)));
  return parts.join(' ');
}

/** Was the load the same in two measurements? Says what is known, and also what is not. */
export function loadsInWords(one, other) {
  const all = powersFor(one.heat, other.heat).map(([key, name]) => {
    const [a, b] = [powerOf(one.heat, key), powerOf(other.heat, key)];
    return { name, a, b, isKnown: a != null && b != null };
  });
  const known = all.filter(({ isKnown }) => isKnown);
  const watts = known
    .map(({ name, a, b }) => tr('{0} {1} against {2}', name, quantity(a, 'W'), quantity(b, 'W')))
    .join(', ');
  const missing = all
    .filter(({ isKnown }) => !isKnown)
    .map(({ name, a, b }) =>
      a == null && b == null
        ? tr('The power of {0} is not known.', name)
        : tr('The power of {0} is known for only one of the two.', name),
    );

  const parts = [];
  if (!known.length) {
    parts.push(tr('It is not known whether the load was the same.'), ...missing);
  } else if (known.some(({ a, b }) => !isSame(a, b))) {
    parts.push(
      tr('The load was not the same, so part of the difference is expected: {0}.', watts),
      ...missing,
    );
  } else if (missing.length) {
    parts.push(
      tr('What was measured of the power was similar: {0}.', watts),
      ...missing,
      tr('So it is not known whether the whole load was the same.'),
    );
  } else {
    parts.push(
      tr('The power was similar: {0}. The work itself can still have been different.', watts),
    );
  }

  const [short, long] = [one.duration_seconds, other.duration_seconds].sort((a, b) => a - b);
  if (long >= LONGER * short) {
    parts.push(
      tr(
        'They did not take the same time, {0} against {1}, and slow parts such as the motherboard need time to warm up.',
        span(one.duration_seconds),
        span(other.duration_seconds),
      ),
    );
  }
  return parts.join(' ');
}

/* ---- the sensors ---- */

/** The difference of every sensor that both measurements have, and in words what was left out. */
export function differences(one, other) {
  const rows = [];
  const [onlyOne, replaced] = [[], []];
  for (const id of sensorsOf(one, other)) {
    const [a, b] = [one.sensors[id], other.sensors[id]];
    const name = nameOf(id, a ? one : other);
    const [part, otherPart] = [one.hardware?.[id], other.hardware?.[id]];
    if (!a || !b) onlyOne.push(name);
    else if (part && otherPart && part !== otherPart) {
      replaced.push(tr('{0} ({1} against {2})', name, part, otherPart));
    } else {
      const value = Math.round((a.avg - b.avg) * 10) / 10;
      const noise = Math.max(REAL, a.counts_as_change_from ?? 0, b.counts_as_change_from ?? 0);
      rows.push({ name, value, strong: Math.abs(value) >= noise });
    }
  }
  const leftOut = [];
  if (onlyOne.length) {
    leftOut.push(tr('Measured in only one of the two, so not compared: {0}.', shortList(onlyOne)));
  }
  if (replaced.length) {
    leftOut.push(tr('Not the same part, so not compared: {0}.', shortList(replaced)));
  }
  return { rows, leftOut: leftOut.join(' ') };
}

function shortList(names) {
  const more = names.length - NAMES;
  if (more < 2) return andList(names);
  return andList([...names.slice(0, NAMES), tr('{0} more', num(more))]);
}
