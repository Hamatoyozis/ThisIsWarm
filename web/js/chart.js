/* The charts: lines over time or over power, bars to both sides of zero, small lines in a list. */

import { css, readableHeatColor, theme } from './colors.js';
import { clamp, el, svg } from './tools.js';
import {
  clock,
  clockWithSeconds,
  DAY,
  day,
  MINUTE,
  num,
  signedDegrees,
  tr,
  when,
} from './words.js';

const LEFT = 34;
const TOP = 22;
const BOTTOM = 24;
const ROOM_FOR_NAMES = 128;
const STEPS = [1, 2, 5, 10, 20, 25, 50, 100, 200, 500];

/** Words in the place of a chart that has nothing to show. */
export const empty = (box, text) =>
  box.replaceChildren(el('p', { className: 'soft', style: 'padding:30px 0', textContent: text }));

/** lines: [{name, color}] */
export const drawLegend = (box, lines) =>
  box.replaceChildren(
    ...lines.map(({ name, color }) => el('span', { textContent: name, style: `--c:${color}` })),
  );

/**
 * Draws lines, and answers with a function that moves a marker to a point (null hides it).
 *
 * xs: numbers from low to high, times unless `format` is given.
 * lines: [{name, short, color, values, unit}], a value for every x, null where there is none.
 * options:
 *   label      what the chart shows, for a screen reader
 *   from, to   the ends of the x axis, when they are not the first and the last x
 *   min, max, step   the y axis, when it is not worked out from the values
 *   unit       of the names at the ends of the lines
 *   format     how to write an x that is not a time
 *   gap        the longest hole that a line may cross
 *   marks      [{x, text}], upright lines with a word
 *   names      write the name of a line at its end, when there is room
 *   peak       mark the highest point
 *   dots       a dot on every point
 *   onPick     called with the index of the point that was clicked
 */
export function drawLines(box, height, xs, lines, options = {}) {
  const width = box.clientWidth;
  if (!width) return null;
  lines = lines.filter((line) => line.values?.some((v) => v != null));
  if (!lines.length) {
    empty(box, tr('There are no measurements in this period.'));
    return null;
  }
  const frame = makeFrame(width, height, xs, lines, options);
  const picture = svg('svg', {
    height,
    viewBox: `0 0 ${width} ${height}`,
    role: 'img',
    tabindex: 0,
    'aria-label': options.label ?? '',
  });
  drawGrid(picture, frame);
  for (const mark of options.marks ?? []) drawMark(picture, frame, mark);
  const ends = lines.map((line) => drawLine(picture, frame, xs, line, options));
  if (frame.names) drawNames(picture, frame, ends, options.unit ?? '°');
  if (options.peak) drawPeak(picture, frame, xs, lines);

  const marker = uprightLine(frame, 'var(--cpu)', 2);
  const cursor = uprightLine(frame, 'var(--ink)');
  const tip = el('div', { className: 'tip', hidden: true });
  picture.append(marker, cursor);
  followPointer(picture, frame, xs, lines, cursor, tip, options);
  box.replaceChildren(picture, tip);
  return (i) => moveTo(marker, i == null ? null : frame.x(xs[i]));
}

/** The scales of a chart: x and y turn a value into a place in the picture. */
function makeFrame(width, height, xs, lines, options) {
  const from = options.from ?? xs[0];
  const to = options.to ?? xs.at(-1);
  const values = lines.flatMap((line) => line.values).filter((v) => v != null);
  const highest = values.reduce((a, b) => Math.max(a, b));
  const lowest = values.reduce((a, b) => Math.min(a, b));

  const spread = Math.max(4, highest - Math.min(lowest, options.min ?? lowest));
  const step = options.step ?? STEPS.find((s) => spread / s <= 5) ?? STEPS.at(-1);
  const low = options.min ?? Math.max(0, Math.floor((lowest - 1) / step) * step);
  const high =
    options.max ?? Math.max(low + step, Math.ceil((highest + step * 0.15) / step) * step);

  const names = Boolean(options.names) && width > 640;
  const right = width - (names ? ROOM_FOR_NAMES : 8);
  const bottom = height - BOTTOM;
  const words = options.format ?? timeFormat(to - from);
  return {
    ...{ width, height, right, bottom, from, to, low, high, step, names },
    x: (value) => LEFT + ((value - from) / (to - from || 1)) * (right - LEFT),
    y: (value) => TOP + (1 - (value - low) / (high - low)) * (bottom - TOP),
    valueAt: (x) => from + ((x - LEFT) / (right - LEFT)) * (to - from),
    format: words,
    axisFormat: options.format ?? (to - from > 2 * DAY ? day : words),
  };
}

function timeFormat(length) {
  if (length > 2 * DAY) return when;
  return length < 10 * MINUTE ? clockWithSeconds : clock;
}

function drawGrid(picture, { height, right, from, to, low, high, step, x, y, axisFormat }) {
  for (let value = low; value <= high + 0.01; value += step) {
    const place = { x1: LEFT, x2: right, y1: y(value), y2: y(value) };
    picture.append(
      svg('line', { ...place, stroke: value === low ? 'var(--axis)' : 'var(--line)' }),
      svg('text', { x: LEFT - 6, y: y(value) + 4, 'text-anchor': 'end' }, value),
    );
  }
  const count = Math.max(2, Math.floor(right / 130));
  for (let i = 0; i <= count; i++) {
    const value = from + ((to - from) * i) / count;
    const anchor = i === 0 ? 'start' : i === count ? 'end' : 'middle';
    const place = { x: x(value), y: height - 5, 'text-anchor': anchor };
    picture.append(svg('text', place, axisFormat(value)));
  }
}

function uprightLine({ bottom }, stroke, width = 1) {
  return svg('line', { y1: TOP, y2: bottom, stroke, 'stroke-width': width, visibility: 'hidden' });
}

function moveTo(line, x) {
  line.setAttribute('visibility', x == null ? 'hidden' : 'visible');
  if (x == null) return;
  line.setAttribute('x1', x);
  line.setAttribute('x2', x);
}

function drawMark(picture, frame, { x, text }) {
  const line = uprightLine(frame, 'var(--soft)', 1.5);
  line.setAttribute('stroke-dasharray', '6 4');
  moveTo(line, frame.x(x));
  picture.append(
    line,
    svg('text', { x: frame.x(x) + 6, y: TOP - 7, 'text-anchor': 'start' }, text),
  );
}

/** Draws one line, broken where the readings are too far apart. Answers with its last point. */
function drawLine(picture, frame, xs, line, { gap = Infinity, dots }) {
  const points = xs
    .map((x, i) => ({ x, value: line.values[i] }))
    .filter(({ value }) => value != null);
  const breaks = (a, b) => !a || !b || b.x - a.x > gap;
  const place = ({ x, value }) => `${frame.x(x).toFixed(1)} ${frame.y(value).toFixed(1)}`;
  const path = points.map((p, i) => (breaks(points[i - 1], p) ? 'M' : 'L') + place(p)).join('');
  picture.append(
    svg('path', {
      d: path,
      fill: 'none',
      stroke: line.color,
      'stroke-width': 2,
      'stroke-linejoin': 'round',
      'stroke-linecap': 'round',
    }),
  );
  // a point with a hole on both sides is no line, so it needs a dot to be seen at all
  const alone = (p, i) => breaks(points[i - 1], p) && breaks(p, points[i + 1]);
  for (const point of dots ? points : points.filter(alone)) {
    picture.append(
      svg('circle', {
        cx: frame.x(point.x),
        cy: frame.y(point.value),
        r: dots ? 4 : 2,
        fill: line.color,
        stroke: 'var(--card)',
        'stroke-width': dots ? 2 : 0,
      }),
    );
  }
  const last = points.at(-1);
  return { line, x: frame.x(last.x), y: frame.y(last.value), value: last.value };
}

/** The name of every line at its end. Names that would cover each other are moved down. */
function drawNames(picture, { right }, ends, unit) {
  let free = -Infinity;
  for (const { line, x, y, value } of ends.sort((a, b) => a.y - b.y)) {
    const at = Math.max(y, free);
    free = at + 17;
    const place = { class: 'strong', x: right + 16, y: at + 4 };
    const text = `${line.short ?? line.name} ${num(value)}${unit}`;
    picture.append(
      svg('path', {
        d: `M${x + 3} ${y}L${right + 12} ${at}`,
        stroke: line.color,
        fill: 'none',
        'stroke-width': 1,
      }),
      svg('text', place, text),
    );
  }
}

function drawPeak(picture, frame, xs, lines) {
  let peak = null;
  for (const line of lines) {
    line.values.forEach((value, i) => {
      if (value != null && (!peak || value > peak.value)) peak = { value, x: xs[i], line };
    });
  }
  const [x, y] = [frame.x(peak.x), frame.y(peak.value)];
  const toTheRight = x < frame.right * 0.7;
  picture.append(
    svg('circle', {
      cx: x,
      cy: y,
      r: 5,
      fill: peak.line.color,
      stroke: 'var(--card)',
      'stroke-width': 2,
    }),
    svg(
      'text',
      {
        class: 'strong',
        x: x + (toTheRight ? 10 : -10),
        y: y - 7,
        'text-anchor': toTheRight ? 'start' : 'end',
      },
      `${num(peak.value)}° · ${frame.format(peak.x)}`,
    ),
  );
}

/** The upright line and the small table that follow the pointer or the arrow keys. */
function followPointer(picture, frame, xs, lines, cursor, tip, { gap = 0, onPick }) {
  let at = xs.length - 1;

  /** A line that is drawn through a hole has a value there too: the last one before it. */
  const valueAt = ({ values }, i) => {
    for (let k = i; k >= 0 && xs[i] - xs[k] <= gap; k--) if (values[k] != null) return values[k];
    return values[i];
  };
  const showPoint = (i) => {
    at = clamp(i, 0, xs.length - 1);
    const x = frame.x(xs[at]);
    moveTo(cursor, x);
    const rows = lines.map((line) => {
      const value = valueAt(line, at);
      const text = value == null ? tr('Not available') : num(value, 1) + (line.unit ?? '°');
      const mark = el('i', { style: `--c:${line.color}` });
      return el('div', {}, mark, el('b', { textContent: text }), ` ${line.name}`);
    });
    tip.replaceChildren(el('div', { textContent: frame.format(xs[at]) }), ...rows);
    tip.hidden = false;
    const fits = x + 12 + tip.offsetWidth <= frame.width;
    tip.style.left = `${fits ? x + 12 : Math.max(0, x - tip.offsetWidth - 12)}px`;
  };
  const hide = () => {
    moveTo(cursor, null);
    tip.hidden = true;
  };
  const nearest = (event) => {
    const value = frame.valueAt(event.clientX - picture.getBoundingClientRect().left);
    const distance = (i) => Math.abs(xs[i] - value);
    return xs.reduce((best, _, i) => (distance(i) < distance(best) ? i : best), 0);
  };

  picture.addEventListener('pointermove', (event) => showPoint(nearest(event)));
  picture.addEventListener('pointerleave', hide);
  picture.addEventListener('blur', hide);
  picture.addEventListener('focus', () => picture.matches(':focus-visible') && showPoint(at));
  picture.addEventListener('keydown', (event) => {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!move) return;
    event.preventDefault();
    showPoint(at + move);
  });
  if (onPick) picture.addEventListener('click', (event) => onPick(nearest(event)));
}

/** Bars to both sides of zero. rows: [{name, value, strong, title}]; a weak one is only noise. */
export function drawBars(box, rows, least = 4) {
  const most = Math.max(least, ...rows.map(({ value }) => Math.abs(value ?? 0)));
  const bar = ({ value, strong }) => {
    if (value == null) return null;
    const width = (Math.abs(value) / most) * 50;
    const color = !strong ? 'var(--axis)' : value > 0 ? theme.change.at(-1)[1] : theme.change[0][1];
    const side =
      value >= 0
        ? 'left:50%;border-radius:0 4px 4px 0'
        : `left:${50 - width}%;border-radius:4px 0 0 4px`;
    return el('i', { style: `width:${width}%;${side};--c:${color}` });
  };
  box.replaceChildren(
    ...rows.map((row) =>
      el(
        'div',
        { className: row.strong ? '' : 'same', title: row.title ?? '' },
        el('span', { textContent: row.name }),
        el('p', {}, bar(row)),
        el('b', { textContent: row.value == null ? '–' : signedDegrees(row.value) }),
      ),
    ),
  );
}

let sparklines = 0;

/** A small line without numbers, in the colours of the heat. */
export function sparkline(values = []) {
  const points = values.map((value, i) => ({ i, value })).filter(({ value }) => value != null);
  if (points.length < 2) return el('i');
  const all = points.map(({ value }) => value);
  const low = Math.min(...all);
  const high = Math.max(low + 4, ...all);
  const x = (i) => ((i / (values.length - 1)) * 166 + 1).toFixed(1);
  const y = (value) => 31 - ((value - low) / (high - low)) * 28;

  const id = `sparkline-${sparklines++}`;
  const colors = svg('linearGradient', {
    ...{ id, gradientUnits: 'userSpaceOnUse' },
    ...{ x1: 0, x2: 0, y1: y(low), y2: y(high) },
  });
  for (const offset of [0, 0.25, 0.5, 0.75, 1]) {
    const color = css(readableHeatColor(low + (high - low) * offset));
    colors.append(svg('stop', { offset, 'stop-color': color }));
  }
  const picture = svg('svg', {
    viewBox: '0 0 168 34',
    preserveAspectRatio: 'none',
    'aria-hidden': true,
  });
  const path = points.map(({ i, value }) => `${x(i)} ${y(value).toFixed(1)}`).join('L');
  picture.append(
    colors,
    svg('path', {
      d: `M${path}`,
      fill: 'none',
      stroke: `url(#${id})`,
      'stroke-width': 2,
      'stroke-linejoin': 'round',
      'vector-effect': 'non-scaling-stroke',
    }),
  );
  return picture;
}
