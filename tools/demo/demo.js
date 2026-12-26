/* The demonstration: the same page, with an imaginary PC in place of the program. It talks to
   nobody. tools/make_demo.py puts this file into a copy of web/, before js/main.js, and api.js asks
   window.warmDemo in place of the monitor. */

import * as answers from './answers.js';
import { addBand } from './band.js';
import { begin, pc } from './pc.js';

/* ---- what the visitor chose, in this browser only ---- */

function chosen() {
  try {
    return JSON.parse(localStorage.getItem('warm-demo')) ?? {};
  } catch {
    return {};
  }
}

function keep(choice) {
  try {
    localStorage.setItem('warm-demo', JSON.stringify({ ...chosen(), ...choice }));
  } catch {
    // this browser keeps nothing; the demonstration works without it
  }
}

/* ---- the tools that the page asks for ---- */

let book; // the PCs, the languages and the themes
const jobs = [];

function look() {
  const { theme, own, model } = chosen();
  const now = structuredClone(book.look);
  if (book.themes[theme]) now.theme = theme;
  now.theme_now = own ?? book.themes[now.theme];
  now.model = model ?? 'auto';
  now.stamp = JSON.stringify([now.language, now.theme, now.model, own ? 1 : 0]);
  return now;
}

function dashboard({ minutes, full }) {
  const running = jobs.filter((job) => !job.ended);
  const short = {
    look: null,
    ...answers.reading(),
    measuring: running.map((job) => ({ ...answers.describeJob(job), before: job.before })),
    leaders: answers.leaders(),
  };
  if (!full) return short;
  const list = [...jobs].reverse();
  return {
    ...short,
    heat: answers.heat(minutes),
    history: answers.history(minutes),
    peaks: answers.peaks(minutes),
    measurements: list.map((job) => ({
      ...answers.describeJob(job),
      heat: answers.measured(job),
    })),
    jobs: {
      jobs: list.map((job) => ({
        ...answers.describeJob(job),
        cpu_temp_max: answers.peakOfJob(job),
      })),
    },
    alerts: { alerts: [], rules: [] },
    findings: { findings: [], counts: {} },
    system: null,
    software: null,
    muted_until: null,
  };
}

const TOOLS = {
  get_look: look,
  set_look({ language, theme, model }) {
    if (language) keep({ language });
    if (theme) keep({ theme, own: null });
    if (model) keep({ model });
    return language ? { ...look(), language } : look();
  },
  save_theme({ theme }) {
    if (!theme?.colors || !theme.heat) throw new Error(pc.words.say.not_here);
    keep({ own: { ...book.themes.thermal, ...theme } });
    return look();
  },
  get_dashboard: dashboard,
  start_job({ name, note }) {
    const ts = Date.now();
    const job = { id: jobs.length + 1, name, note, ts, before: answers.minuteBefore(ts) };
    jobs.push(job);
    return answers.describeJob(job);
  },
  stop_job({ job: id }) {
    const job = jobs.find((one) => String(one.id) === String(id));
    if (!job) throw new Error(pc.words.say.not_here);
    job.ended = Date.now();
    return answers.describeJob(job);
  },
};

async function call(tool, args = {}) {
  if (!TOOLS[tool]) throw new Error(pc.words.say.not_here);
  return TOOLS[tool](args);
}

/* ---- start ---- */

async function read(name) {
  const answer = await fetch(`demo/${name}.json`);
  if (!answer.ok) throw new Error(`demo/${name}.json: ${answer.status}`);
  return answer.json();
}

/** The address may say what to show: ?pc=intel-hybrid-laptop&scene=render */
async function start() {
  const asked = Object.fromEntries(new URLSearchParams(location.search));
  const kept = chosen();
  const index = await read('index');
  const wanted = asked.lang ?? kept.language ?? (navigator.language ?? '').slice(0, 2);
  const language = index.languages.includes(wanted) ? wanted : 'en';
  const id = [asked.pc ?? kept.pc, index.pcs[0]].find((name) => index.pcs.includes(name));
  const [look_, words] = await Promise.all([read(`look.${language}`), read(`${id}.${language}`)]);
  book = look_;
  begin(id, words, asked.scene);
  addBand(book, (choice) => {
    keep(choice);
    location.href = location.pathname;
  });
  return look();
}

const ready = start();
window.warmDemo = { look: () => ready, call };
