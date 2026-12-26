/* Draws the report of the measurements in Node.js for test_demo.py: a page that has only what the
   report needs, and what it says as JSON.

     node tests/try_compare.mjs   */

/* ---- the page ---- */

const byId = {};

class Element {
  constructor(tag) {
    Object.assign(this, { tag, children: [], dataset: {}, style: { setProperty() {} } });
    Object.assign(this, { clientWidth: 900, hidden: false, words: '', parent: null });
  }
  append(...items) {
    for (const item of items) {
      if (item instanceof Element) item.parent = this;
      this.children.push(item);
    }
  }
  replaceChildren(...items) {
    const isInside = (element) => element && (element === this || isInside(element.parent));
    if (document.activeElement !== this && isInside(document.activeElement)) {
      document.activeElement = document.body;
    }
    [this.children, this.words] = [[], ''];
    this.append(...items);
  }
  remove() {
    this.parent.children = this.parent.children.filter((child) => child !== this);
  }
  get lastChild() {
    return this.children.at(-1);
  }
  set textContent(text) {
    this.replaceChildren();
    this.words = String(text);
  }
  get textContent() {
    return this.words + this.children.map((child) => child.textContent ?? child).join('');
  }
  set id(id) {
    byId[id] = this;
    this.name = id;
  }
  get id() {
    return this.name;
  }
  focus() {
    document.activeElement = this;
  }
  setAttribute() {}
  addEventListener() {}
  closest() {
    return new Element('details');
  }
}

const make = (tag) => new Element(tag);
Object.assign(globalThis, {
  window: globalThis,
  localStorage: { getItem: () => null, setItem() {} },
  document: {
    body: make('body'),
    documentElement: make('html'),
    createElement: make,
    createElementNS: (_, tag) => make(tag),
    getElementById: (id) => byId[id] ?? Object.assign(make('div'), { id }),
  },
  warmDemo: { look: async () => ({ language: 'en', locale: 'en', texts: {} }) },
});
document.activeElement = document.body;

const { loadInWords, loadsInWords, differences } = await import('../web/js/compare.js');
const { drawReport } = await import('../web/js/measurement.js');
const { choice, state } = await import('../web/js/state.js');

/* ---- measurements ---- */

const sensor = (avg) => ({ before: avg, avg, max: avg + 1, end: avg, change: 0, at_end: 'same' });
const watts = (avg, percent_measured = 100) => ({ before: avg, avg, percent_measured });

/** load: {cpu, gpu}: watts, or [watts, percent measured] */
function heat(load, sensors = { pkg: 50, gpu: 40 }, more = {}) {
  const powers = Object.entries(load).map(([part, w]) => [`${part}_power`, watts(...[w].flat())]);
  return {
    sensors: Object.fromEntries(Object.entries(sensors).map(([id, avg]) => [id, sensor(avg)])),
    names: Object.fromEntries(Object.keys(sensors).map((id) => [id, `old ${id}`])),
    load: Object.fromEntries(powers),
    ...more,
  };
}

const compared = (one, other, minutes = [10, 10]) =>
  loadsInWords(
    { heat: heat(one), duration_seconds: minutes[0] * 60 },
    { heat: heat(other), duration_seconds: minutes[1] * 60 },
  );

const loads = {
  nothing: compared({}, {}),
  one_side: compared({ cpu: 90, gpu: 200 }, {}),
  idle_and_not: compared({ cpu: 5, gpu: 8 }, { cpu: 19, gpu: 8 }),
  the_same: compared({ cpu: 142, gpu: 200 }, { cpu: 139, gpu: 210 }),
  no_card_power: compared({ cpu: 142 }, { cpu: 139 }),
  card_only_differs: compared({ cpu: 60, gpu: 20 }, { cpu: 60, gpu: 31 }),
  mostly_missing: compared({ cpu: [142, 20], gpu: 200 }, { cpu: 139, gpu: 200 }),
  much_longer: compared({ cpu: 142, gpu: 200 }, { cpu: 139, gpu: 200 }, [5, 60]),
};

const during = (before, avg) => {
  const one = heat({ cpu: avg, gpu: 8 });
  one.load.cpu_power.before = before;
  return loadInWords(one);
};
const changes = { small: during(5, 19), none: during(60, 62), unknown: loadInWords(heat({})) };

/* ---- the sensors ---- */

const [card, other] = [{ hardware: { gpu: 'Big card' } }, { hardware: { gpu: 'Small card' } }];
state.heat = { sensors: [{ id: 'pkg', name: 'CPU package', short: 'CPU' }] };
const parts = {
  gone: differences(heat({}, { pkg: 50, gpu: 40, d1: 30 }), heat({}, { pkg: 53, gpu: 41 })),
  other_card: differences(heat({}, undefined, card), heat({}, undefined, other)),
  same_card: differences(heat({}, undefined, card), heat({}, undefined, card)),
};

/* ---- the report on the page ---- */

const series = (values) => ({ first: 0, step_ms: 1000, values: { pkg: values } });
const measurement = (id, values) => ({
  ...{ id, name: `m${id}`, ts: id * 1e6, duration_seconds: 600, running: false },
  heat: { ...heat({ cpu: 60, gpu: 8 }), series: series(values) },
});
state.board = {
  measurements: [measurement(3, [50, 51, 52]), measurement(2, [50, 51]), measurement(1, [50])],
};
choice.lines = ['pkg'];
drawReport();
const isChart = () => byId['r-chart'].children[0]?.tag === 'svg';
const charts = [isChart()];

const lists = byId['r-old'].children[0];
drawReport(); // a new reading came
const stays = byId['r-old'].children[0] === lists;

byId['r-to'].focus();
byId['r-to'].onchange({ target: { value: '1' } });
const focus = [document.activeElement.id, document.activeElement === byId['r-to']];

byId['r-show'].focus();
byId['r-show'].onchange({ target: { value: '1' } }); // its chart has one reading
charts.push(isChart());
focus.push(document.activeElement.id);

const chart = { charts, says: byId['r-chart'].textContent, legend: byId['r-legend'].textContent };
console.log(JSON.stringify({ loads, changes, parts, chart, focus, stays }));
