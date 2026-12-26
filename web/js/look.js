/* Language, colours and 3D model: one choice for the page and for the desktop widgets. */

import { notDone } from './actions.js';
import { call } from './api.js';
import { colorAt, contrast, fromHex, toHex, wearTheme } from './colors.js';
import { page, state } from './state.js';
import { $, download, el, toggle } from './tools.js';
import { num, tr } from './words.js';

let busy = false;
let drawnStamp = ''; // the look that is drawn now
let draft = null; // the theme in the editor

/** Another language or model needs the whole page again. Other colours only have to be drawn. */
function wear(look) {
  const before = state.look;
  state.look = look;
  if (look.language !== (before?.language ?? 'en') || look.model !== before?.model) {
    location.reload();
    return;
  }
  draft = null;
  drawnStamp = '';
  wearTheme(look.theme_now);
  drawLook();
  page.draw();
}

/** Somebody changed the look elsewhere: in the desktop program, or in a file of a theme. */
export async function followLook(stamp) {
  if (busy || !state.look || stamp === state.look.stamp) return;
  busy = true;
  try {
    wear(await call('get_look', { texts: true }));
  } catch (error) {
    console.warn(error);
  } finally {
    busy = false;
  }
}

async function change(tool, args, done = '') {
  const say = $('l-say');
  say.textContent = tr('Working…');
  busy = true;
  try {
    const look = await call(tool, { ...args, texts: true });
    say.textContent = done;
    wear(look);
  } catch (error) {
    say.textContent = notDone(error);
  } finally {
    busy = false;
  }
}

export function drawLook() {
  $('l-note').textContent = tr('One choice for the page and for the desktop widgets.');
  const { look } = state;
  if (!look || drawnStamp === look.stamp) return;
  drawnStamp = look.stamp;
  // with one language there is nothing to choose
  const languages = look.languages.length > 1 ? look.languages : [];
  const models = look.models.map((name) => [name, name]);
  $('l-pick').replaceChildren(
    ...(languages.length
      ? list('language', tr('Language'), look.chosen_language, [
          ['auto', tr('As in Windows')],
          ...languages.map(({ code, name }) => [code, name]),
        ])
      : []),
    ...list('model', tr('3D model'), look.model, [
      ['auto', tr('The one that fits this PC')],
      ...models,
    ]),
  );
  $('l-packs').replaceChildren(...look.themes.map(themeButton));
  if ($('l-edit').open) drawEditor();
}

function list(key, label, chosen, options) {
  const id = `l-${key}`;
  const onchange = (event) => change('set_look', { [key]: event.target.value });
  const rows = options.map(([value, textContent]) =>
    el('option', { value, textContent, selected: value === chosen }),
  );
  return [
    el('label', { htmlFor: id, textContent: label }),
    el('select', { id, onchange }, ...rows),
  ];
}

function themeButton({ id, name, error, colors, ink, heat }) {
  if (error) {
    const text = el('span', { textContent: `${name}: ${error}` });
    return el('div', { className: 'pack no', title: error }, text);
  }
  const button = toggle(
    id === state.look.theme,
    { className: 'pack', onclick: () => change('set_look', { theme: id }) },
    el('i'),
    el('span', { textContent: name }),
  );
  button.style.setProperty('--p-card', colors[1]);
  button.style.setProperty('--p-accent', colors[2]);
  button.style.setProperty('--p-ink', ink);
  button.style.setProperty('--p-heat', `linear-gradient(to right,${heat.join()})`);
  return button;
}

/* ---- the editor: the whole page shows a colour while it is chosen ---- */

export function openOrCloseEditor() {
  if ($('l-edit').open) drawEditor();
  else if (draft) forgetDraft();
}

function forgetDraft() {
  draft = null;
  wearTheme(state.look.theme_now);
  page.draw();
}

function showDraft() {
  wearTheme(draft);
  page.draw();
  checkDraft();
}

/** The words on the page must stay readable, so a theme that hides them cannot be saved. */
function checkDraft() {
  const { readable, color_names: names } = state.look;
  const color = (key) => fromHex(draft.colors[key]);
  const bad = readable
    .map(([a, b, least]) => ({ a, b, least, has: contrast(color(a), color(b)) }))
    .filter(({ has, least }) => has < least);
  const list = bad.map(({ a, b, has, least }) =>
    tr(
      '"{0}" on "{1}" ({2}, at least {3} is needed)',
      names[a],
      names[b],
      num(has, 1),
      num(least, 1),
    ),
  );
  $('l-bad').textContent = bad.length ? tr('Not readable enough yet: {0}.', list.join(', ')) : '';
  $('l-save').disabled = bad.length > 0 || !$('l-name').value.trim();
}

function drawEditor() {
  draft ??= { ...structuredClone(state.look.theme_now), name: { en: '' }, by: '' };
  const { colors, lines, name } = draft;
  const names = Object.entries(state.look.color_names);
  $('l-form').replaceChildren(
    el('p', {
      className: 'small soft',
      textContent: tr(
        'The page shows every change at once. Nothing is kept until it is saved. A saved theme is a small file in data/themes, and it can be sent to others.',
      ),
    }),
    el('h3', { textContent: tr('Colours of the page') }),
    el(
      'div',
      { className: 'mix' },
      ...names.map(([key, text]) => el('label', {}, colorInput(colors, key), text)),
    ),
    el('h3', { textContent: tr('Colours of the heat, from cold to hot') }),
    stepsEditor(draft.heat, 0, 150),
    el('h3', { textContent: tr('Colours of a change, from cooler to warmer') }),
    stepsEditor(draft.change, -60, 60),
    el('h3', { textContent: tr('Lines of the chart') }),
    el('div', { className: 'steps' }, ...lines.map((_, i) => colorInput(lines, i))),
    el('p', { id: 'l-bad' }),
    el(
      'div',
      { className: 'row', style: 'margin-top:18px' },
      el('label', {
        className: 'hide',
        htmlFor: 'l-name',
        textContent: tr('Name of the theme'),
      }),
      el('input', {
        id: 'l-name',
        maxLength: 30,
        value: name.en,
        placeholder: tr('A name, such as Night'),
        oninput: (event) => {
          name.en = event.target.value.trim();
          checkDraft();
        },
      }),
      ...editorButtons(),
    ),
  );
  checkDraft();
}

/** A colour of the draft. where[key] is changed while it is being chosen. */
const colorInput = (where, key) =>
  el('input', {
    type: 'color',
    value: where[key],
    oninput: (event) => {
      where[key] = event.target.value;
      showDraft();
    },
  });

/** The steps of a scale: a colour and its temperature. steps is a part of the draft. */
function stepsEditor(steps, min, max) {
  const again = () => {
    showDraft();
    drawEditor();
  };
  const button = (sign, title, onclick) =>
    el('button', { className: 'do', type: 'button', textContent: sign, title, onclick });
  const remove = (i) =>
    button('−', tr('Remove the step'), () => {
      steps.splice(i, 1);
      again();
    });
  const add = () =>
    button('+', tr('Add a step'), () => {
      const middle = (steps.at(-2)[0] + steps.at(-1)[0]) / 2;
      steps.splice(-1, 0, [Math.round(middle), toHex(colorAt(steps, middle))]);
      again();
    });
  const degreesInput = (step) =>
    el('input', {
      type: 'number',
      min,
      max,
      value: step[0],
      ariaLabel: tr('Degrees'),
      onchange: (event) => {
        step[0] = +event.target.value;
        steps.sort((a, b) => a[0] - b[0]);
        again();
      },
    });
  const rows = steps.map((step, i) =>
    el(
      'label',
      {},
      colorInput(step, 1),
      degreesInput(step),
      '°',
      steps.length > 2 ? remove(i) : null,
    ),
  );
  return el('div', { className: 'steps' }, ...rows, steps.length < 12 ? add() : null);
}

function editorButtons() {
  const button = (textContent, onclick, id = '') =>
    el('button', { className: 'do', type: 'button', id, textContent, onclick });
  const file = el('input', {
    type: 'file',
    accept: '.json,application/json',
    hidden: true,
    onchange: () => addTheme(file.files[0]),
  });
  return [
    button(
      tr('Save the theme'),
      () => change('save_theme', { theme: draft }, tr('The theme was saved and chosen.')),
      'l-save',
    ),
    button(tr('Undo the changes'), () => {
      forgetDraft();
      drawEditor();
    }),
    button(tr('Save as a file'), saveThemeAsFile),
    button(tr('Add a theme from a file'), () => file.click()),
    file,
  ];
}

function saveThemeAsFile() {
  const saved = draft.name.en ? draft : state.look.theme_now;
  const name = saved.name.en.toLowerCase().replace(/[^a-z0-9]+/g, '-');
  download(`${name}.json`, saved);
}

async function addTheme(file) {
  try {
    const added = JSON.parse(await file.text());
    await change('save_theme', { theme: added }, tr('The theme was added and chosen.'));
  } catch (error) {
    $('l-say').textContent = notDone(error);
  }
}
