/* What the program would answer about the imaginary PC, in the same form as its own answers. */

import {
  between,
  clamp,
  DAY,
  dice,
  live,
  MINUTE,
  pc,
  PROGRAMS,
  round,
  SCENES,
  settled,
  START,
  temperature,
} from './pc.js';

/** What a chart shows beside the temperatures. */
const LOADS = {
  cpu_power: (sample) => sample.cpuPower,
  gpu_power: (sample) => (pc.power.gpu ? sample.gpuPower : null),
  cpu_load: (sample) => sample.cpuLoad,
  gpu_load: (sample) => (pc.power.gpu ? sample.gpuLoad : null),
};

const isValue = (x) => x != null;

function mean(list) {
  const values = list.filter(isValue);
  return values.length ? values.reduce((a, b) => a + b) / values.length : null;
}

/** 2026-01-31T18:30:00+01:00, in the time of this PC. */
function iso(time) {
  const ahead = -new Date(time).getTimezoneOffset();
  const two = (n) => String(Math.floor(Math.abs(n))).padStart(2, '0');
  const local = new Date(time + ahead * MINUTE).toISOString().slice(0, 19);
  return `${local}${ahead < 0 ? '-' : '+'}${two(ahead / 60)}:${two(ahead % 60)}`;
}

/** Divides samples into steps of the same length, and reads one value from each. */
function inSteps(list, from, stepMs, count, read) {
  const steps = Array.from({ length: count }, () => []);
  for (const sample of list) {
    const step = Math.min(count - 1, Math.floor((sample.time - from) / stepMs));
    steps[step]?.push(read(sample));
  }
  return steps;
}

/* ---- a period ---- */

export function heat(minutes) {
  const end = Date.now();
  const start = end - minutes * MINUTE;
  const count = 180;
  const stepMs = Math.ceil((end - start) / count);
  const samples = between(start, end);
  const avg = {};
  const stats = {};
  for (const sensor of pc.sensors) {
    let top = null;
    const steps = inSteps(samples, start, stepMs, count, (sample) => {
      const value = temperature(sample, sensor);
      if (value != null && (!top || value > top.value)) top = { value, time: sample.time };
      return value;
    });
    if (!top) continue;
    const values = steps.flat().filter(isValue);
    avg[sensor.id] = steps.map((step) => round(mean(step)));
    stats[sensor.id] = {
      min: values.reduce((a, b) => Math.min(a, b)),
      avg: round(mean(values)),
      max: top.value,
      max_ts: top.time,
    };
  }
  return {
    unit: '°C',
    groups: pc.words.groups,
    sensors: structuredClone(pc.words.sensors),
    start,
    end,
    stats,
    series: { start, step_ms: stepMs, avg },
    graphics_cards: [],
    compare: compare(start, end),
  };
}

/** The heat at the same power, now and a week ago: that is where the dust shows. */
function compare(from, end) {
  const [NOW, A_WEEK_AGO] = [1, 0.9]; // the dust
  const { cpu, gpu } = pc.power;
  const curve = (part, watts, step) => {
    const rows = [];
    if (!watts) return rows;
    const at = (power, dust) =>
      part === 'cpu' ? settled(power, 30, dust).cpu : settled(cpu[1] * 0.4, power, dust).gpu;
    for (let p = Math.ceil(watts[0] / step) * step + step / 2; p < watts[1]; p += step) {
      rows.push([p, round(at(p, NOW) + dice(p)), round(at(p, A_WEEK_AGO) + dice(p + 1))]);
    }
    return rows;
  };
  const middle = cpu[1] * 0.7;
  const warmer = settled(middle, 90, NOW).cpu - settled(middle, 90, A_WEEK_AGO).cpu;
  const changeOf = ({ part, ratio, number }) =>
    part === 'cpu' ? warmer * ratio : (dice(number) - 0.4) * 0.9;
  const columns = ['power_w', 'recent_c', 'earlier_c'];
  return {
    recent: [from, end],
    earlier: [START - 7 * DAY, from],
    minutes_compared: 212,
    same_power_of: ['cpu', 'gpu'],
    available: true,
    change: Object.fromEntries(
      pc.sensors.map((sensor) => [sensor.id, sensor.isMissing ? null : round(changeOf(sensor))]),
    ),
    cooling: {
      cpu: { columns, rows: curve('cpu', cpu, 10) },
      gpu: { columns, rows: curve('gpu', gpu, 20) },
    },
  };
}

export function history(minutes) {
  const end = Date.now();
  const from = end - minutes * MINUTE;
  const count = 240;
  const stepMs = (end - from) / count;
  const read = {
    cpu_temp_max: (sample) => sample.cpu,
    gpu_temp: (sample) => sample.gpu,
    ...LOADS,
  };
  const samples = between(from, end);
  const metrics = Object.values(read).map((f) => inSteps(samples, from, stepMs, count, f));
  const rows = [];
  for (let i = 0; i < count; i++) {
    if (!metrics[0][i].length) continue;
    const cells = metrics.flatMap((steps) => {
      const values = steps[i].filter(isValue);
      return values.length ? [round(mean(values)), round(Math.max(...values))] : [null, null];
    });
    rows.push([Math.round(from + i * stepMs), ...cells]);
  }
  return {
    from: iso(from),
    to: iso(end),
    coverage: { percent_of_period: 100 },
    metrics: {},
    series: {
      bucket_seconds: stepMs / 1000,
      columns: ['ts_ms', ...Object.keys(read).flatMap((name) => [`${name}.avg`, `${name}.max`])],
      rows,
    },
  };
}

/** The hottest moment of every 10 minutes, the five hottest of them. */
export function peaks(minutes) {
  const best = new Map();
  for (const sample of between(Date.now() - minutes * MINUTE, Infinity)) {
    const part = Math.floor(sample.time / (10 * MINUTE));
    if (!(best.get(part)?.cpu >= sample.cpu)) best.set(part, sample);
  }
  const hottest = [...best.values()].sort((a, b) => b.cpu - a.cpu).slice(0, 5);
  return {
    peaks: hottest.map(({ time, cpu, cpuPower, scene }) => ({
      time: iso(time),
      ts: time,
      value: round(cpu),
      cpu_power_w: round(cpuPower),
      top_programs: Object.entries(SCENES[scene].programs)
        .sort((a, b) => b[1][0] - a[1][0])
        .slice(0, 3)
        .map(([key, [cpu_percent]]) => ({ name: PROGRAMS[key].name, cpu_percent })),
    })),
  };
}

/* ---- a measurement ---- */

/** Every value of one sample: the temperatures and the loads. */
const everything = (sample) => ({
  ...Object.fromEntries(pc.sensors.map((sensor) => [sensor.id, temperature(sample, sensor)])),
  ...Object.fromEntries(Object.entries(LOADS).map(([name, read]) => [name, read(sample)])),
});

/** The averages of the minute before a moment. */
export function minuteBefore(time) {
  const lists = {};
  for (const sample of between(time - MINUTE, time)) {
    for (const [id, value] of Object.entries(everything(sample))) (lists[id] ??= []).push(value);
  }
  return Object.fromEntries(Object.entries(lists).map(([id, list]) => [id, round(mean(list))]));
}

export const describeJob = ({ id, name, note, ts, ended }) => ({
  id,
  name,
  note,
  started: iso(ts),
  ts,
  ended: ended ? iso(ended) : null,
  running: !ended,
  duration_seconds: Math.round(((ended ?? Date.now()) - ts) / 1000),
});

export const peakOfJob = ({ ts, ended }) => ({
  value: round(Math.max(...between(ts, ended ?? Infinity).map(({ cpu }) => cpu), 0), 0),
  unit: '°C',
  available: true,
});

/** What a measurement found: every sensor before it, during it and at its end. */
export function measured({ ts, ended }) {
  const end = ended ?? Date.now();
  const first = ts - MINUTE;
  const tail = clamp((end - ts) / 4, 5000, 30000);
  const stepMs = Math.max(1000, Math.ceil((end - first) / 48));
  const count = Math.ceil((end - first) / stepMs);
  const samples = between(first, end).map((sample) => ({
    time: sample.time,
    values: everything(sample),
  }));
  const word = (change) => {
    if (change >= 2) return 'up';
    return change <= -2 ? 'down' : 'same';
  };
  const found = { sensors: {}, load: {}, values: {} };
  for (const id of [...pc.sensors.map((sensor) => sensor.id), ...Object.keys(LOADS)]) {
    const valuesIn = (from, to) =>
      samples
        .filter(({ time, values }) => time >= from && time < to && values[id] != null)
        .map(({ time, values }) => ({ time, value: values[id] }));
    const average = (list) => mean(list.map(({ value }) => value));
    const during = valuesIn(ts, end);
    if (!during.length) continue;
    const before = average(valuesIn(first, ts));
    const avg = average(during);
    const late = average(valuesIn(end - tail, end));
    const top = during.reduce((a, b) => (b.value > a.value ? b : a));
    const row = {
      before: round(before),
      avg: round(avg),
      min: round(Math.min(...during.map(({ value }) => value))),
      max: round(top.value),
      max_ts: top.time,
      end: round(late),
    };
    if (!LOADS[id] && before != null && late != null) {
      Object.assign(row, {
        change: round(late - before),
        change_avg: round(avg - before),
        counts_as_change_from: 2,
        at_end: word(late - before),
        during: word(avg - before),
      });
    }
    if (LOADS[id]) row.percent_measured = 100;
    found[LOADS[id] ? 'load' : 'sensors'][id] = row;
    const steps = inSteps(samples, first, stepMs, count, ({ values }) => values[id]);
    found.values[id] = steps.map((step) => round(mean(step)));
  }
  return {
    unit: '°C',
    sensors: found.sensors,
    names: Object.fromEntries(pc.words.sensors.map(({ id, name }) => [id, name])),
    hardware: Object.fromEntries(
      pc.words.sensors
        .filter(({ group, hardware }) => hardware && ['gpu', 'disk'].includes(group))
        .map(({ id, hardware }) => [id, hardware]),
    ),
    load: found.load,
    series: { first, step_ms: stepMs, values: found.values },
  };
}

/* ---- now ---- */

const statistics = {}; // of every value since the page was opened

/** The least, the average and the most of a value until now. */
function count(key, value, time, digits) {
  const all = (statistics[key] ??= { min: value, max: value, sum: 0, times: 0, last: null });
  if (all.last !== time) {
    all.last = time;
    all.min = Math.min(all.min, value);
    all.max = Math.max(all.max, value);
    all.sum += value;
    all.times++;
  }
  return {
    min: round(all.min, digits),
    avg: round(all.sum / all.times, digits),
    max: round(all.max, digits),
  };
}

/** The recorded answer of the program, with the numbers of this moment in it. */
export function reading() {
  const sample = live();
  const { words, sensors } = pc;
  const current = structuredClone(words.current);
  const { cpu, gpu, memory } = current;
  const now = Object.fromEntries(sensors.map((sensor) => [sensor.id, temperature(sample, sensor)]));
  const hottest = now[words.top] ?? sample.cpu;
  const [cpuShare, gpuShare] = [sample.cpuLoad / 100, sample.gpuLoad / 100];

  const set = (key, target, value, digits = 0) => {
    if (!target?.available || value == null) return;
    target.value = round(value, digits);
    const all = count(key, value, sample.time, digits);
    if (target.since_start) target.since_start = all;
  };
  Object.assign(current, {
    ts: sample.time,
    timestamp: iso(sample.time),
    age_seconds: 0,
    fresh: true,
    statistics_since: iso(START),
  });
  set('cpu.temp_max', cpu.temp_max, hottest);
  set('cpu.temp_avg', cpu.temp_avg, hottest - 5);
  set('cpu.power', cpu.package_power, sample.cpuPower, 1);
  set('cpu.load', cpu.load_total, sample.cpuLoad);
  set('cpu.clock', cpu.clock, cpu.clock.value * (1.04 - 0.1 * cpuShare));
  if (cpu.margin_to_tj_max?.available) {
    cpu.margin_to_tj_max.value = round(cpu.tj_max.value - hottest, 0);
  }
  for (const row of cpu.cores?.rows ?? []) moveCore(row, sample, hottest);

  const fan = clamp(24 + Math.max(0, (sample.gpu ?? 40) - 38) * 1.5);
  if (gpu) {
    set('gpu.temp', gpu.temp, now.gpu ?? sample.gpu);
    set('gpu.load', gpu.load, sample.gpuLoad);
    set('gpu.power', gpu.power, sample.gpuPower, 1);
    set('gpu.clock', gpu.clock, gpu.clock?.value * (0.35 + 0.7 * Math.sqrt(gpuShare)));
    set('gpu.fan', gpu.fan, fan);
    if (gpu.fan_rpm?.available) gpu.fan_rpm.value = Math.round(fan * 31);
    set('gpu.memory', gpu.memory_used, gpu.memory_total?.value * (0.08 + 0.5 * gpuShare));
  }
  for (const card of current.gpus ?? []) {
    if (!card.main) {
      card.temp = now[card.id] ?? card.temp;
      continue;
    }
    // what the real card did not tell stays empty here too
    const known = (name, value) => (card[name] == null ? null : value);
    Object.assign(card, {
      temp: now.gpu ?? card.temp,
      hot_spot: known('hot_spot', now.gpu_hot ?? card.hot_spot),
      load: Math.round(sample.gpuLoad),
      power: known('power', round(sample.gpuPower)),
      clock: gpu?.clock?.value ?? card.clock,
      fan: known('fan', Math.round(fan)),
      fan_rpm: known('fan_rpm', Math.round(fan * 31)),
      mem_used_mb: gpu?.memory_used?.value ?? card.mem_used_mb,
    });
  }
  for (const row of current.heat ?? []) row.temp = now[row.id] ?? null;
  for (const { index, temp } of current.disks ?? []) {
    if (temp?.available) temp.value = Math.round(now[`d${index}`] ?? temp.value);
  }
  set('memory', memory.used, memory.total.value * SCENES[pc.scene].memory);
  const byKey = Object.fromEntries(words.sensors.map(({ key, id }) => [key, now[id]]));
  for (const row of current.sensors?.rows ?? []) moveSensor(row, sample, byKey);
  current.mood = mood(Math.max(hottest, now.gpu ?? 0), sample.time);
  return { current, heat_now: now };
}

function moveCore(row, { time, cpuLoad }, hottest) {
  const share = cpuLoad / 100;
  // the cores are most different from each other in the middle, not at rest or at full load
  const spread = 38 * Math.min(1, share * 2, (1 - share) * 3 + 0.1);
  row.load = Math.round(
    clamp(cpuLoad + (dice(Math.floor(time / 1000) + row.core * 31) - 0.5) * spread),
  );
  if (row.temp == null) return;
  const shake = (dice(Math.floor(time / 2000) + row.core) - 0.5) * 2;
  row.temp = round(hottest - 9 * dice(row.core + 3) + shake, 0);
  Object.assign(row, count(`core ${row.core}`, row.temp, time, 0));
}

/** A row of the full table of sensors: key, name, kind, chip, value, unit, min, avg, max. */
function moveSensor(row, sample, temperatures) {
  const [key, , kind, , value] = row;
  const isGpu = /gpu/i.test(key);
  const load = isGpu ? sample.gpuLoad : sample.cpuLoad;
  const moves = {
    Temperature: () => temperatures[key],
    Fan: () => value * (0.55 + 0.5 * Math.min(1, (sample.cpu - 30) / 60)),
    Voltage: () => value * (1 + (dice(Math.floor(sample.time / 1000)) - 0.5) * 0.004),
    Power: () => value * (0.3 + (0.9 * load) / 100),
    Load: () => clamp(load),
  };
  const next = moves[kind]?.();
  if (next == null) return;
  const digits = { Voltage: 3, Fan: 0 }[kind] ?? 1;
  const all = count(key, next, sample.time, digits);
  [row[4], row[6], row[7], row[8]] = [round(next, digits), all.min, all.avg, all.max];
}

let lastMood = { level: null, since: 0, number: 0 };

/** A line about the heat. It stays for 40 seconds, and it does not jump at the edge of a level. */
function mood(value, time) {
  const { mood: levels } = pc.words;
  let { level } = lastMood;
  const isPast =
    level == null || value >= levels[level][0] + 2 || (level && value < levels[level - 1][0] - 2);
  if (isPast) level = levels.findIndex(([limit]) => value < limit);
  if (level !== lastMood.level || time > lastMood.since + 40_000) {
    lastMood = { level, since: time, number: lastMood.number + 1 };
  }
  const [, feels, lines] = levels[level];
  return { feels, says: lines[lastMood.number % lines.length] };
}

/** Which programs use the most now. */
export function leaders() {
  const { programs } = SCENES[pc.scene];
  const moment = Math.floor(Date.now() / 3000);
  const size = Math.min(1, pc.words.current.memory.total.value / 33000);
  const row = (key, value) => {
    const { name } = PROGRAMS[key];
    return { key, exe: name, name, hint: null, processes: 1, value };
  };
  const most = (rows) => rows.sort((a, b) => b.value - a.value);
  const byLoad = (i) =>
    most(
      Object.entries(programs)
        .filter(([, loads]) => loads[i])
        .map(([key, loads]) =>
          row(key, round(loads[i] * (0.96 + 0.08 * dice(moment + i + key.length)))),
        ),
    );
  const [cpu, gpu] = [byLoad(0), byLoad(1)];
  const ram = most(
    Object.keys(programs).map((key) => row(key, Math.round(PROGRAMS[key].memory * size))),
  );
  const sum = (rows) => rows.reduce((total, { value }) => total + value, 0);
  return {
    available: true,
    ts: moment,
    cpu,
    gpu,
    ram,
    total: { cpu: round(sum(cpu)), cpu_rest: 0, gpu: round(sum(gpu)), ram: sum(ram) },
  };
}
