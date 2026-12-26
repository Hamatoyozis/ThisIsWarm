/* Which parts of the model this PC has, and where each of its sensors stands on them. */

import { cards, isCore, sensors, state } from './state.js';
import { average } from './tools.js';
import { tr } from './words.js';

/** A sensor of a graphics card: gpu, gpu2_mem, gpu_hot... */
const OF_CARD = /^(gpu\d*)(_\w+)?$/;
/** Parts with a temperature of their own in the thermal view: two graphics cards and two disks. */
const OWN_HEAT = [1, 2, 3, 6];

/** info: the text of board.bin, as model/kit.py wrote it. */
export function findPlaces(info) {
  const pc = state.current?.pc ?? {};
  const known = pc.parts ?? {}; // sensor id -> the part of the model that it stands on
  const slots = placeCards();
  const hasDisk = Object.values(known).includes('m2');
  const numbers = Object.fromEntries(Object.entries(info.parts).map(([n, part]) => [part, +n]));

  const partOfCard = (id) => {
    const [, card, suffix = ''] = id.match(OF_CARD) ?? [];
    return card ? { part: known[card] ?? slots[card], suffix } : null;
  };
  /** The point of a sensor on the model, or null when nobody knows where it is. */
  const pointOf = (id) => {
    const card = partOfCard(id);
    if (card) {
      if (!card.part || (card.part === 'igpu' && card.suffix)) return null;
      return info.anchors[card.part + card.suffix];
    }
    if (known[id]) return info.anchors[known[id]];
    if (id.startsWith('nvme') && !hasDisk) return null;
    if (isCore(id) && info.whole) return null; // this model has one chip, without cores
    const measured = pc.at?.[id]; // from the file of the board, in parts of its size
    const ownPoint = pc.picture_is_own && info.anchors[id];
    if (!measured || !info.board || ownPoint) return info.anchors[id];
    const [left, top, width, height] = info.board;
    return [left + width * measured[0], top - height * measured[1], 0.5];
  };

  const places = {};
  for (const { id } of sensors()) {
    const point = pointOf(id);
    if (!point) continue;
    const card = partOfCard(id);
    const part = known[id] ?? card?.part;
    const number = numbers[part];
    places[id] = {
      point,
      kind: known[id] ?? (card ? card.part + card.suffix : id),
      side: OWN_HEAT.includes(number) ? number : 0,
    };
  }
  const parts = new Set([...Object.values(slots), ...Object.values(known)]);
  return { parts, places, views: findViews(info, places, parts) };
}

/** The first two graphics cards that are not inside the CPU stand in the two slots. */
function placeCards() {
  const free = ['gpu', 'gpu2'];
  const slots = {};
  for (const card of cards()) {
    if (!card.integrated && free.length) slots[card.id] = free.shift();
  }
  return slots;
}

/** Where the camera can stand, and which labels are shown there. */
function findViews(info, places, parts) {
  const ids = Object.keys(places);
  const middle = (list) => [0, 1, 2].map((i) => average(list.map((id) => places[id].point[i])));
  const radius = (list) => {
    const [x, y] = middle(list);
    const distances = list.map((id) =>
      Math.hypot(places[id].point[0] - x, places[id].point[1] - y),
    );
    return Math.max(...distances);
  };
  const cpu = ids.filter((id) => isCore(id) || id === 'pkg' || id === 'cpu_board');
  const gpu = ids.filter((id) => id.startsWith('gpu') && places[id].side);
  const disks = ids.filter((id) => /^(m2b?|satab?)$/.test(places[id].kind));
  const whole = parts.has('gpu2') && info.wide ? info.wide : info;

  const views = {
    all: {
      name: tr('Everything'),
      target: whole.mid,
      distance: whole.far,
      labels: ids.filter((id) => !isCore(id) && !/^nvme|^cpu_board$|_hot$/.test(id)),
    },
  };
  if (cpu.length) {
    views.cpu = {
      name: tr('CPU'),
      target: middle(cpu),
      distance: 22,
      height: 1.12,
      labels: ids.filter((id) => cpu.includes(id) || id === 'vrm'),
    };
  }
  if (gpu.length) {
    views.gpu = {
      name: tr('Graphics'),
      target: middle(gpu),
      distance: (info.reach?.gpu ?? 5.5) * 8 + radius(gpu) * 1.1,
      labels: gpu,
    };
  }
  if (disks.length) {
    views.disk = {
      name: tr('Disks'),
      target: middle(disks),
      distance: 32 + radius(disks) * 1.7,
      labels: ids.filter((id) => disks.includes(id) || id.startsWith('nvme') || id === 'pch'),
    };
  }
  return views;
}
