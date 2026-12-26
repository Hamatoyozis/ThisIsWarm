/* Takes the pictures of the guides from the demonstration, so nobody's real PC is in them.

     py tools/make_demo.py --serve                       in one window
     node tools/record_demo.mjs docs/pictures/warm.gif   in another one; about a minute

   The name of the file says which picture it is:

     warm       a PC that goes from doing nothing to doing everything
     page       the top of the page
     compare    two measurements against each other, before and after the dust was blown out
     share      shown where somebody shares a link to the project: 1280 by 640 and less than 1 MB,
                as GitHub asks

   Needs Node.js 22 or later, Microsoft Edge or Chrome, and for the moving one ffmpeg. The browser
   shows no window, and it has an empty profile of its own. */

import { execFileSync, spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, join } from 'node:path';
import { setTimeout as wait } from 'node:timers/promises';

const [out = 'warm.gif', site = 'http://127.0.0.1:48650/'] = process.argv.slice(2);

const PICTURES = {
  warm: { take: recordFilm, width: 1200, height: 640, scene: 'rest' },
  page: { take: takePage, width: 1400, height: 945, scene: 'game' },
  compare: { take: takeComparison, width: 1100, height: 900, scene: 'render', scale: 1.5 },
  share: { take: takeShare, width: 1280, height: 640, scene: 'both' },
};
const picture = PICTURES[basename(out).match(/^[a-z]*/)[0]];
if (!picture)
  throw new Error(`the name of the file begins with ${Object.keys(PICTURES).join(', ')}`);

/** What the PC does in the moving picture, and from which second. */
const STORY = [
  [0, 'rest'],
  [4, 'game'],
  [13, 'both'],
];
const END = 42; // seconds
const SPEED = 2.6; // how many seconds pass in one second of the picture

/** The names of the two measurements. */
const MEASUREMENTS = ['With the dust', 'After the cleaning'];

const PAGE_STYLE = '#demo { display: none !important }';
const COMPARE_STYLE = `
  body > *:not(main), main > *:not(#report), #report > *:not(#r-old) { display: none !important }
  main { margin: 0 !important; padding: 0 !important; max-width: none !important }
  #report { margin: 0 !important; border-radius: 0 !important; padding: 34px 40px !important }
  #r-old { margin: 0 !important; padding: 0 !important; border: 0 !important }`;
const SHARE_STYLE = `
  body > *:not(main), main > *:not(.top), #say, #badge, .facts, .goband, .tools, .scrub, #pick,
  .scale { display: none !important }
  .top { padding: 0 !important; min-height: 640px; align-items: center }
  .read { padding-left: 64px; z-index: 2 }
  #big { font-size: 190px !important }
  #name { font-size: 74px; font-weight: 800; letter-spacing: -.02em; line-height: 1;
    margin: 0 0 26px }
  #mood { font-size: 34px !important; margin-top: 14px }
  #line { font-size: 23px; line-height: 1.4; margin-top: 20px; max-width: 25em }`;
const SHARE_LINE =
  'Every heat sensor of your Windows PC, live and over time. Free and open. Nothing leaves it.';
const FILM_STYLE = `
  #demo .pickone, #demo > .small, #d-dust, nav, .range, #h-look, .goband, .tools, .scrub, #pick {
    display: none !important }
  #demo { padding-block: 12px }
  main { margin-top: 0 }
  .top { padding-top: 14px !important; min-height: 600px }`;

/* ---- the browser ---- */

const folder = mkdtempSync(join(tmpdir(), 'warm-'));
const profile = join(folder, 'profile');

function openBrowser() {
  const program = [
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
  ].find(existsSync);
  if (!program) throw new Error('Microsoft Edge or Chrome is needed');
  const options = [
    '--headless=new',
    '--remote-debugging-port=0',
    `--user-data-dir=${profile}`,
    '--no-first-run',
    '--hide-scrollbars',
    '--disable-backgrounding-occluded-windows',
    '--disable-renderer-backgrounding',
    '--disable-background-timer-throttling',
    '--use-angle=d3d11',
    '--enable-unsafe-swiftshader',
    `--window-size=${picture.width},${picture.height}`,
    'about:blank',
  ];
  return spawn(program, options, { stdio: 'ignore' });
}

/** Connects to the page through the DevTools protocol. */
async function connect() {
  const file = join(profile, 'DevToolsActivePort');
  for (let i = 0; !existsSync(file) && i < 100; i++) await wait(100);
  await wait(200);
  const port = readFileSync(file, 'utf8').split('\n')[0].trim();
  const tabs = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
  const socket = new WebSocket(tabs.find(({ type }) => type === 'page').webSocketDebuggerUrl);
  await new Promise((done) => (socket.onopen = done));

  const waiting = new Map();
  let last = 0;
  socket.onmessage = ({ data }) => {
    const { id, result, error } = JSON.parse(data);
    waiting.get(id)?.(result ?? error);
    waiting.delete(id);
  };
  return (method, params = {}) =>
    new Promise((done) => {
      waiting.set(++last, done);
      socket.send(JSON.stringify({ id: last, method, params }));
    });
}

/** A browser is several programs, and each of them keeps files open: it is asked to close, and only
    then ended. */
async function closeBrowser(browser, send) {
  const gone = new Promise((done) => browser.once('exit', done));
  send?.('Browser.close');
  await Promise.race([gone, wait(8000)]);
  if (browser.exitCode === null) {
    try {
      execFileSync('taskkill', ['/T', '/F', '/PID', String(browser.pid)], { stdio: 'ignore' });
    } catch {
      browser.kill();
    }
  }
  await wait(800);
  try {
    rmSync(folder, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 });
  } catch {
    console.log(`could not delete the temporary folder ${folder}`);
  }
}

/* ---- the pictures ---- */

async function openPage(send) {
  // without this the page thinks that nobody looks, and rests
  await send('Emulation.setFocusEmulationEnabled', { enabled: true });
  const { width, height, scene, scale = 1 } = picture;
  const size = { width, height, deviceScaleFactor: scale, mobile: false };
  await send('Emulation.setDeviceMetricsOverride', size);
  // the times in a picture are not the times of whoever takes it
  await send('Emulation.setTimezoneOverride', { timezoneId: 'UTC' });
  const query = `lang=en&pc=intel-nvidia-desktop&scene=${scene}`;
  await send('Page.navigate', { url: `${site}?${query}` });
  const isReady = `/\\d/.test(document.getElementById('big')?.textContent)
    && document.getElementById('gl')?.width > 400`;
  for (let i = 0; !(await run(send, isReady)); i++) {
    if (i > 60) throw new Error(`the demonstration did not open on ${site}`);
    await wait(250);
  }
  await wait(2500);
}

/** Runs a line of JavaScript in the page. */
async function run(send, expression) {
  const { result } = await send('Runtime.evaluate', { expression, awaitPromise: true });
  return result?.value;
}

const addStyle = (send, style) =>
  run(
    send,
    `document.head.append(Object.assign(document.createElement('style'),
    { textContent: ${JSON.stringify(style)} }))`,
  );

const press = (send, id) => run(send, `document.getElementById('${id}').click()`);

/** clip: the part of the page to take, or all that is in the window. */
async function takePicture(send, file, quality, clip) {
  const { data } = await send('Page.captureScreenshot', { format: 'jpeg', quality, clip });
  writeFileSync(file, Buffer.from(data, 'base64'));
}

async function takePage(send) {
  await addStyle(send, PAGE_STYLE);
  await run(send, `dispatchEvent(new Event('resize'))`);
  await wait(20000); // until it is warm
  await takePicture(send, out, 90);
}

async function measure(send, name) {
  await run(send, `document.getElementById('g-name').value = ${JSON.stringify(name)}`);
  await press(send, 'g-go');
  await wait(12000);
  await press(send, 'g-go');
  await wait(3000);
}

/** The same work twice. It is warm before the first one, and cools down before the second, so only
    the dust makes the difference. */
async function takeComparison(send) {
  const [dusty, clean] = MEASUREMENTS;
  await measure(send, dusty);
  await press(send, 'd-dust');
  await wait(40000);
  await measure(send, clean);
  await addStyle(send, COMPARE_STYLE);
  await run(send, `scrollTo(0, 0)`);
  await wait(500);
  const box = await run(
    send,
    `JSON.stringify(document.getElementById('report').getBoundingClientRect())`,
  );
  const { x, y, width, height } = JSON.parse(box);
  await takePicture(send, out, 90, { x, y, width, height, scale: 1 });
}

async function takeShare(send) {
  await addStyle(send, SHARE_STYLE);
  await run(
    send,
    `{
      const box = document.querySelector('.read > div');
      const line = (id, textContent) =>
        Object.assign(document.createElement('p'), { id, textContent });
      box.prepend(line('name', 'ThisIsWarm'));
      box.append(line('line', ${JSON.stringify(SHARE_LINE)}));
      dispatchEvent(new Event('resize'));
    }`,
  );
  await wait(3000);
  await takePicture(send, out, 92);
}

async function recordFilm(send) {
  await addStyle(send, FILM_STYLE);
  await press(send, 'd-rest');
  await wait(1500);
  const frames = [];
  const start = Date.now();
  const seconds = () => (Date.now() - start) / 1000;
  const story = [...STORY];
  while (seconds() < END) {
    if (story.length && seconds() >= story[0][0]) {
      const [, scene] = story.shift();
      await press(send, `d-${scene}`);
    }
    const file = join(folder, `${String(frames.length).padStart(4, '0')}.jpg`);
    await takePicture(send, file, 94);
    frames.push({ file: file.replaceAll('\\', '/'), at: seconds() });
    await wait(60);
  }
  console.log(`${frames.length} pictures in ${END} seconds`);

  const list = frames.map(({ file, at }, i) => {
    const next = frames[i + 1]?.at ?? at + 4; // the last one stays for a while
    return `file '${file}'\nduration ${((next - at) / SPEED).toFixed(4)}`;
  });
  list.push(`file '${frames.at(-1).file}'`, '');
  const listFile = join(folder, 'list.txt');
  writeFileSync(listFile, list.join('\n'));
  const filter = [
    'fps=12,scale=960:-1:flags=lanczos,split[a][b]',
    '[a]palettegen=max_colors=200:stats_mode=full[p]',
    '[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle',
  ].join(';');
  const input = ['-f', 'concat', '-safe', '0', '-i', listFile];
  execFileSync('ffmpeg', ['-y', '-loglevel', 'error', ...input, '-vf', filter, out]);
}

const browser = openBrowser();
let send;
try {
  send = await connect();
  await openPage(send);
  await picture.take(send);
  console.log(out);
} finally {
  await closeBrowser(browser, send);
}
