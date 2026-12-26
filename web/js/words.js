/* Words, numbers and times, in the language of the page. */

import { firstLook } from './api.js';

export const locale = firstLook?.locale ?? 'en';
const texts = firstLook?.texts ?? {};

/**
 * A text in the language of the page, with values in the places of {0}, {1}...
 * The English text is the key in lang/<code>.json, and tools/language.py finds every one of them,
 * so write the text itself here and never a variable.
 */
export const tr = (text, ...values) =>
  (texts[text] || text).replace(/\{(\d)\}/g, (_, i) => values[i] ?? '');

/** "one, two and three" */
export const andList = (items) =>
  items.length > 1
    ? tr('{0} and {1}', items.slice(0, -1).join(', '), items.at(-1))
    : (items[0] ?? '');

/** A text in index.html may go on in the next line. */
const oneLine = (text) => text.trim().replace(/\s+/g, ' ');

/** Turns index.html, which is written in English, to the language of the page. */
export function translatePage() {
  document.documentElement.lang = firstLook?.language ?? 'en';
  for (const element of document.querySelectorAll('[data-t]')) {
    const attributes = element.dataset.t;
    if (!attributes) element.textContent = tr(oneLine(element.textContent));
    else
      for (const a of attributes.split(' ')) element.setAttribute(a, tr(element.getAttribute(a)));
  }
}

/* ---- numbers ---- */

export const num = (value, digits = 0) =>
  value == null
    ? null
    : Number(value).toLocaleString(locale, {
        maximumFractionDigits: digits,
        minimumFractionDigits: digits > 2 ? digits : 0,
      });
export const degrees = (value, digits = 0) => `${num(value, digits)}°`;
export const percent = (value, digits = 0) => `${num(value, digits)}%`;
export const quantity = (value, unit, digits = 0) => `${num(value, digits)} ${unit}`;
export const megabytes = (mb) => (mb >= 1000 ? quantity(mb / 1024, 'GB', 1) : quantity(mb, 'MB'));

/** A difference, always with its sign. */
export const signed = (value, digits = 0) =>
  `${value > 0 ? '+' : value < 0 ? '−' : ''}${num(Math.abs(value), digits)}`;
export const signedDegrees = (value) => `${signed(value, 1)}°`;

/* ---- times ---- */

export const SECOND = 1000;
export const MINUTE = 60 * SECOND;
export const DAY = 24 * 60 * MINUTE;

export const clock = (ms) =>
  new Date(ms).toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' });
export const clockWithSeconds = (ms) => new Date(ms).toLocaleTimeString(locale);
/** 3/4 is one day in London and another in New York, so in English the month is a word. */
export const day = (ms) =>
  new Date(ms).toLocaleDateString(locale, {
    day: 'numeric',
    month: locale.startsWith('en') ? 'short' : 'numeric',
  });
export const when = (ms) =>
  new Date(ms).toDateString() === new Date().toDateString() ? clock(ms) : `${day(ms)} ${clock(ms)}`;

export function ago(ms) {
  const seconds = Math.max(0, Math.round((Date.now() - ms) / SECOND));
  if (seconds < 90) return tr('{0} seconds ago', seconds);
  if (seconds < 5400) return tr('{0} minutes ago', Math.round(seconds / 60));
  if (seconds < 129600) return tr('{0} hours ago', Math.round(seconds / 3600));
  return tr('{0} days ago', Math.round(seconds / 86400));
}

export function span(seconds) {
  if (seconds < 90) return tr('{0} seconds', num(seconds));
  if (seconds < 5400) return tr('{0} minutes', num(seconds / 60));
  return tr('{0} hours', num(seconds / 3600, 1));
}

/** 04:07, and 1:04:07 after an hour. */
export function stopwatch(ms) {
  const seconds = Math.max(0, Math.floor(ms / SECOND));
  const two = (n) => String(n).padStart(2, '0');
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${two(minutes)}:${two(seconds % 60)}`;
  return `${Math.floor(minutes / 60)}:${two(minutes % 60)}:${two(seconds % 60)}`;
}
