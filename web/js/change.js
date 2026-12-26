/* What changed at the same load: the chosen period against the days before it. */

import { drawBars, drawLines, empty } from './chart.js';
import { sensors, state } from './state.js';
import { $ } from './tools.js';
import { degrees, num, signedDegrees, tr, when } from './words.js';

const REAL = 2; // degrees; less than that is within the usual noise

export function drawChange() {
  const compare = state.heat?.compare;
  if (!compare) {
    $('d-say').textContent = tr(
      'The comparison is shown only when there are readings for the chosen period.',
    );
    $('d-bars').replaceChildren();
    return;
  }
  const since = when(compare.recent[0]);
  const before = tr('{0} to {1}', when(compare.earlier[0]), when(compare.earlier[1]));
  if (compare.available) {
    drawComparison(compare, since, before);
  } else {
    $('d-title').textContent = tr('What changed at the same load');
    $('d-say').textContent = whyNot(compare.reason, since);
    $('d-bars').replaceChildren();
  }
  drawCooling(compare.cooling, since, before);
}

function whyNot(reason, since) {
  if (reason.includes('graphics card')) {
    return tr(
      'The graphics card was changed, and there is no earlier history with this one yet. The comparison comes back by itself as the monitor runs.',
    );
  }
  if (reason.startsWith('there is')) {
    return tr(
      'There is no earlier history to compare this period with yet. A shorter period leaves more time before it to compare with, and as the monitor runs, the comparison fills up by itself.',
    );
  }
  return tr(
    'Since {0} there were not enough minutes at the same load as before, so there is nothing to compare. It will appear by itself when there are.',
    since,
  );
}

function drawComparison(compare, since, before) {
  const { change, minutes_compared, same_power_of } = compare;
  const rows = sensors()
    .filter((s) => change[s.id] != null)
    .map((s) => ({ name: s.name, value: change[s.id], strong: Math.abs(change[s.id]) >= REAL }));
  const warmer = rows.filter((row) => row.value >= REAL);
  const cooler = rows.filter((row) => row.value <= -REAL);
  const largest = largestOf([...warmer, ...cooler]);

  $('d-title').textContent = headline(warmer.length, cooler.length);
  const largestInWords =
    largest && tr('The largest change: {0}, {1}.', largest.name, signedDegrees(largest.value));
  const what = [num(minutes_compared), since, before];
  $('d-say').textContent = [
    largestInWords,
    same_power_of?.includes('gpu')
      ? tr(
          '{0} minutes since {1} were compared with minutes of the same CPU and graphics card power, from {2}.',
          ...what,
        )
      : tr(
          '{0} minutes since {1} were compared with minutes of the same CPU power, from {2}. The power of the graphics card is not known, so it may have worked more or less than before.',
          ...what,
        ),
    tr(
      'A change of less than {0} counts as normal. The temperature of the room is not measured, and a warm room raises them all together.',
      degrees(REAL),
    ),
  ]
    .filter(Boolean)
    .join(' ');
  drawBars($('d-bars'), rows);
}

export const largestOf = (rows) =>
  rows.reduce((a, b) => (a && Math.abs(a.value) >= Math.abs(b.value) ? a : b), null);

function headline(warmer, cooler) {
  if (!warmer && !cooler) return tr('At the same load, the heat did not change');
  const sensorsInWords =
    warmer >= cooler
      ? warmer === 1
        ? tr('one sensor is warmer')
        : tr('{0} sensors are warmer', warmer)
      : cooler === 1
        ? tr('one sensor is cooler')
        : tr('{0} sensors are cooler', cooler);
  return tr('At the same load, {0} than before', sensorsInWords);
}

/** Heat by power, now and before: two lines for the CPU and two for the graphics card. */
function drawCooling(cooling, since, before) {
  $('d-cl').textContent = tr(
    'The coloured line: since {0}. The light line: from {1}.',
    since,
    before,
  );
  for (const part of ['cpu', 'gpu']) {
    const box = $(`d-${part}`);
    box.parentElement.hidden = !sensors().some((s) => s.group === part);
    const rows = cooling?.[part]?.rows ?? []; // [watts, degrees now, degrees before]
    if (rows.length < 2) {
      empty(box, tr('There are not enough minutes at different levels of power yet.'));
      continue;
    }
    const lines = [
      { name: tr('before'), color: 'var(--soft)', values: rows.map((row) => row[2]) },
      { name: tr('Now'), color: `var(--${part})`, values: rows.map((row) => row[1]) },
    ];
    const watts = rows.map((row) => row[0]);
    drawLines(box, 210, watts, lines, {
      label: tr('Temperature by power, now against before'),
      format: (value) => `${num(value)} W`,
      dots: true,
    });
  }
}
