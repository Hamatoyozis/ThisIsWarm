/* Runs the demonstration in Node.js for test_demo.py: a browser that has only what it needs, one
   question to every tool, and what came back as JSON.

     node tests/try_demo.mjs <folder of the site> <language> <PC> */

import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { setTimeout as wait } from 'node:timers/promises';
import { pathToFileURL } from 'node:url';

const [site, language, pc] = process.argv.slice(2);

/* ---- the browser ---- */

const kept = {};
const element = () => ({ append() {}, after() {}, setAttribute() {}, children: [], style: {} });
Object.assign(globalThis, {
  window: globalThis,
  location: { search: `?lang=${language}&pc=${pc}&scene=render`, pathname: '/' },
  localStorage: {
    getItem: (key) => kept[key] ?? null,
    setItem: (key, value) => (kept[key] = value),
  },
  document: { createElement: element, querySelector: element },
  fetch: async (path) => ({
    ok: true,
    json: async () => JSON.parse(readFileSync(resolve(site, path), 'utf8')),
  }),
});
await import(pathToFileURL(resolve(site, 'demo/demo.js')));
const { look, call } = window.warmDemo;

/* ---- the questions ---- */

const started = await look();
const job = await call('start_job', { name: 'x', note: 'page' });
await wait(2200);
const during = await call('get_dashboard', { minutes: 60, full: false });
await call('stop_job', { job: String(job.id) });
const { current, heat, heat_now, history, leaders, measurements, peaks } = await call(
  'get_dashboard',
  { minutes: 60, full: true },
);
const { rows, columns } = history.series;
const rowsOfLonger = [];
for (const minutes of [360, 1440, 10080, 43200]) {
  const longer = await call('get_dashboard', { minutes, full: true });
  rowsOfLonger.push(longer.history.series.rows.length);
}
const refused = await call('open_window').catch((error) => error.message);

console.log(
  JSON.stringify({
    language: started.language,
    running: during.measuring.length,
    now: heat_now,
    top: current.cpu.temp_max.value,
    mood: current.mood,
    stats: heat.stats,
    rows: rows.length,
    columns: rows.every((row) => row.length === columns.length),
    measured: Object.keys(measurements[0].heat.sensors).length,
    peaks: peaks.peaks.map(({ value }) => value),
    leaders: leaders.cpu.length,
    long: rowsOfLonger,
    theme: (await call('set_look', { theme: 'contrast' })).theme,
    other: (await call('set_look', { language: 'xx' })).language,
    refused,
  }),
);
