/* The page of ThisIsWarm. It reads the monitor every second and draws what changed.

   Every part of the page has its own file here, and draws from what state.js holds. Everything that
   connects the parts is in this file. No framework and no build step: change a file and reload. */

import { call } from './api.js';
import { drawChange } from './change.js';
import { wearTheme } from './colors.js';
import { drawControl } from './control.js';
import { drawFindings, drawWindowsLog } from './findings.js';
import {
  drawChart,
  drawMarked,
  drawMoment,
  drawSensors,
  drawTemperatures,
  isPlaying,
  playOrStop,
} from './heat.js';
import { drawHeatMap } from './heatmap.js';
import { drawLook, followLook, openOrCloseEditor } from './look.js';
import { drawButton, drawReport, running, startOrStop } from './measurement.js';
import { loadModel, model } from './model.js';
import { drawBoardSensors, drawConnection, drawNow, showSection } from './now.js';
import { drawAlerts, drawJobs, drawPeaks, drawPeriod, drawPowerAndLoad } from './past.js';
import { drawClosing, drawPrograms, searchPrograms } from './programs.js';
import { drawStartup, openStartupSettings } from './startup.js';
import {
  choice,
  goToStep,
  onMoment,
  onPick,
  page,
  seatLines,
  sensors,
  state,
  stepTimes,
} from './state.js';
import { drawSystem } from './system.js';
import { $, el, remember, toggle } from './tools.js';
import { SECOND, tr, translatePage } from './words.js';
import { drawWho, refreshWho } from './who.js';

const PERIODS = [
  [60, tr('An hour')],
  [360, tr('6 hours')],
  [1440, tr('A day')],
  [10080, tr('A week')],
  [43200, tr('30 days')],
];
const LONGEST_TRAIL = 3000; // readings that are kept for a running measurement

/* ---- reading ---- */

/** full: also everything that is drawn every half a minute, and not every second. */
const readMonitor = (full) => call('get_dashboard', { minutes: choice.minutes, full });

/** What every answer brings, also the short one. */
function take(answer) {
  state.current = answer.current;
  state.temperatures = answer.heat_now ?? {};
  state.measuring = answer.measuring ?? [];
  state.leaders = answer.leaders ?? null;
  state.closing = answer.closing ?? null;
  if (answer.look) followLook(answer.look.stamp);
  const { current, trail } = state;
  if (!current?.available) return;
  loadModel();
  if (trail.at(-1)?.ts !== current.ts) trail.push({ ts: current.ts, values: state.temperatures });
  if (trail.length > LONGEST_TRAIL) trail.shift();
}

function takeAll(answer) {
  take(answer);
  state.board = answer;
  state.history = answer.history;
  state.heat = answer.heat ?? null;
  state.steps = state.heat ? stepTimes(state.heat) : [];
  if (!state.heat) return;
  seatLines();
}

let isReading = false;

async function everySecond() {
  if (isReading || document.hidden) return;
  isReading = true;
  try {
    take(await readMonitor(false));
    state.failures = 0;
  } catch {
    state.failures++;
  }
  isReading = false;
  drawNow();
  drawBoardSensors();
  drawLive();
  refreshWho();
  drawClosing();
}

async function load() {
  const asked = choice.minutes;
  $('c-temp').classList.add('busy');
  try {
    const answer = await readMonitor(true);
    if (asked !== choice.minutes) return; // another period was chosen meanwhile, and is on its way
    takeAll(answer);
    drawEverything();
  } catch (error) {
    console.warn(error);
  } finally {
    if (asked === choice.minutes) $('c-temp').classList.remove('busy');
  }
}

/* ---- drawing ---- */

/** A part that has nothing to show on this PC is hidden. */
function showParts() {
  const hasHeat = sensors().length > 0 || !state.heat;
  for (const id of ['all', 'heat', 'change']) showSection(id, hasHeat);
  for (const id of ['goband', 'scrub', 'scale', 'p-hot']) $(id).hidden = !hasHeat;
  // a recording of another PC has only some of the parts that are about Windows
  const { recording, also = [] } = state.current?.pc ?? {};
  for (const id of ['who', 'programs', 'startup', 'findings', 'security', 'usage']) {
    showSection(id, !recording || also.includes(id));
  }
}

/** What follows the last reading: everything with a temperature, unless a past moment is chosen. */
function drawLive() {
  drawButton();
  if (choice.step == null) {
    drawTemperatures();
    if (choice.sensor) drawMarked();
    drawModel();
  }
  if (running()) drawReport();
}

function drawCharts() {
  drawChart();
  drawHeatMap();
  drawPowerAndLoad();
  drawPeriod();
  drawChange();
  drawReport();
}

function drawModel() {
  model.update();
  model.draw();
}

/** Everything whose colours are painted by the page and do not come from style.css. */
function drawColored() {
  drawNow();
  drawSensors();
  drawCharts();
  drawLive();
}

function drawEverything() {
  showParts();
  drawColored();
  drawBoardSensors();
  $('m-at').max = state.steps.length;
  if (!isPlaying()) goToStep(choice.step);
  drawPeaks();
  drawAlerts();
  drawJobs();
  drawWho();
  drawPrograms();
  drawStartup();
  drawFindings();
  drawSystem();
  drawControl();
  drawLook();
}

/** Text cannot be stretched as a picture is, so the charts are drawn again in another width. */
function redrawWhenResized(box) {
  let width = 0;
  const watcher = new ResizeObserver(() => {
    if (box.clientWidth === width) return;
    width = box.clientWidth;
    if (state.board) drawCharts();
  });
  watcher.observe(box);
}

/* ---- the page ---- */

function drawPeriods() {
  $('range').replaceChildren(
    ...PERIODS.map(([minutes, textContent]) => {
      const onclick = () => {
        choice.minutes = minutes;
        choice.step = null; // a step of the old period is another moment in the new one
        remember('warm-range', minutes);
        drawPeriods();
        $(`r${minutes}`).focus({ preventScroll: true });
        load();
      };
      return toggle(minutes === choice.minutes, { id: `r${minutes}`, textContent, onclick });
    }),
  );
}

function drawFoot() {
  const sources = tr(
    'Sources: LibreHardwareMonitor with PawnIO (CPU, motherboard, fans and voltages; AMD and Intel graphics), NVIDIA NVML (NVIDIA cards), Windows (load, memory, programs, startup, disks, event log, protections and data use). When the sensor reader is off, CPU readings come from Core Temp if it is open.',
  );
  const honesty = tr(
    'A value that was not measured is shown as "not available" and is never estimated. CPU power alone does not tell whether the power supply is weak.',
  );
  $('foot').append(el('p', { textContent: sources }), el('p', { textContent: honesty }));
}

function listen() {
  onPick(drawSensors, drawMarked, drawChart, drawReport, drawModel);
  onMoment(drawMoment, drawTemperatures, drawMarked, drawModel);
  page.load = load;
  page.busyChanged = () => drawButton(true);
  page.draw = () => {
    model.recolor();
    if (state.board) drawColored();
  };

  $('h-look').onclick = () => $('look').scrollIntoView();
  $('g-go').onclick = startOrStop;
  $('g-name').onkeydown = ({ key }) => key === 'Enter' && startOrStop();
  $('m-play').onclick = playOrStop;
  $('m-at').oninput = ({ target }) => {
    if (isPlaying()) playOrStop();
    goToStep(+target.value);
  };
  $('p-find').oninput = searchPrograms;
  $('b-open').onclick = openStartupSettings;
  $('winlog').ontoggle = drawWindowsLog;
  $('l-edit').ontoggle = openOrCloseEditor;
  document.onvisibilitychange = () => document.hidden || load();
  redrawWhenResized($('c-temp'));
}

translatePage();
wearTheme(state.look?.theme_now);
document.documentElement.classList.remove('wait'); // until here nothing was shown
if (!PERIODS.some(([minutes]) => minutes === choice.minutes)) choice.minutes = PERIODS[0][0];
drawPeriods();
drawFoot();
drawConnection();
drawButton();
listen();
load();
setInterval(everySecond, SECOND);
setInterval(() => document.hidden || load(), 30 * SECOND);
setInterval(drawConnection, 5 * SECOND); // "the last reading: 40 seconds ago"
setInterval(() => running() && !document.hidden && drawButton(), SECOND); // its stopwatch
