/* The colours of the chosen theme, and what is worked out from them. A colour here is [r, g, b]. */

import { clamp } from './tools.js';

/** themes/thermal.json, for a page that finds no theme. */
const FIRST = {
  colors: { bg: '#150f3d', ink: '#f3f0ff', card: '#1e1752', axis: '#6a5fba' },
  lines: ['#3aa3e6', '#ea7a30', '#a07cf0', '#12ac2e', '#ec5a98', '#b9980f'],
  heat: [
    [25, '#33197a'],
    [37, '#5f219f'],
    [50, '#a6249a'],
    [62, '#dd2f6e'],
    [74, '#ff6b35'],
    [87, '#ffb52e'],
    [100, '#fff3b0'],
  ],
  change: [
    [-10, '#6fdcff'],
    [-4, '#2f86b8'],
    [0, '#342c66'],
    [4, '#b23f6c'],
    [10, '#ff8450'],
  ],
};

/** The theme that the page wears now. Only wearTheme changes it.
    @type {{
      colors: Object<string, string>,
      lines: string[],
      heat: [number, string][],
      change: [number, string][],
    }} */
export let theme = FIRST;
let readable = {}; // degrees -> the colour of thin lines and digits

export function wearTheme(next) {
  theme = next ?? FIRST;
  readable = {};
  const root = document.documentElement;
  const { bad } = theme.colors;
  for (const [name, color] of Object.entries(theme.colors))
    root.style.setProperty(`--${name}`, color);
  root.style.colorScheme = isDark() ? 'dark' : 'light';
  root.style.setProperty('--iron', gradient(theme.heat, 'to top'));
  if (bad) root.style.setProperty('--on-bad', textOn(fromHex(bad)));
  const logo = document.getElementById('logo'); // a project with another name has none
  if (logo) logo.src = isDark() ? 'logo-on-dark.svg' : 'logo-on-light.svg';
}

export const isDark = () => luminance(fromHex(theme.colors.bg)) < 0.3;

/* ---- one colour ---- */

export const fromHex = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
export const toHex = (color) => '#' + color.map((c) => c.toString(16).padStart(2, '0')).join('');
export const css = (color) => `rgb(${color.join()})`;

/** Relative luminance and contrast, as WCAG 2 defines them. */
function luminance(color) {
  const [r, g, b] = color
    .map((c) => c / 255)
    .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(one, other) {
  const [dark, light] = [luminance(one), luminance(other)].sort((a, b) => a - b);
  return (light + 0.05) / (dark + 0.05);
}

const mix = (from, to, part) => from.map((c, i) => Math.round(c + (to[i] - c) * part));

/** The colour of the theme that reads better on top of this one. */
function textOn(color) {
  const { bg, ink } = theme.colors;
  return contrast(color, fromHex(bg)) > contrast(color, fromHex(ink)) ? bg : ink;
}

/* ---- a scale: [value, colour] from low to high ---- */

export function colorAt(stops, value) {
  const next = stops.findIndex(([v]) => value <= v);
  if (next === 0) return fromHex(stops[0][1]);
  if (next < 0) return fromHex(stops.at(-1)[1]);
  const [low, from] = stops[next - 1];
  const [high, to] = stops[next];
  return mix(fromHex(from), fromHex(to), (value - low) / (high - low));
}

export function gradient(stops, to, low = stops[0][0], high = stops.at(-1)[0]) {
  const place = (value) => (((value - low) / (high - low)) * 100).toFixed(1);
  return `linear-gradient(${to},${stops.map(([v, color]) => `${color} ${place(v)}%`).join()})`;
}

/** One scale for the model, the cores, the list and the heat map. */
export const heatColor = (degrees) => colorAt(theme.heat, degrees);
export const changeColor = (degrees) => colorAt(theme.change, degrees);
/** Where a temperature stands on the scale: 0 at its cold end, 1 at its hot end. */
export function heatPlace(degrees) {
  const [low, high] = [theme.heat[0][0], theme.heat.at(-1)[0]];
  return clamp((degrees - low) / (high - low), 0, 1);
}

/** For thin lines and digits: moved towards the colour of the text until it reads on a panel. */
export function readableHeatColor(degrees) {
  const key = Math.round(degrees);
  if (readable[key]) return readable[key];
  const [color, ink, card] = [
    heatColor(degrees),
    fromHex(theme.colors.ink),
    fromHex(theme.colors.card),
  ];
  const enough = contrast(ink, card) > 16 ? 7 : 3.2;
  let moved = color;
  for (let part = 0; part < 1 && contrast(moved, card) < enough; part += 0.05) {
    moved = mix(color, ink, part);
  }
  return (readable[key] = moved);
}

/** The style of a small tile with a temperature on it. */
export function tileStyle(degrees) {
  if (degrees == null) return '--b:var(--tube);--f:var(--soft)';
  const color = heatColor(degrees);
  return `--b:${css(color)};--f:${textOn(color)}`;
}
