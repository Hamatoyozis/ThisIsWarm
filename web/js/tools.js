/* The small tools that every part of the page uses. */

export const $ = (id) => document.getElementById(id);

/** An element with its properties and what is inside it. Children that are null are left out. */
export function el(tag, props = {}, ...children) {
  const element = Object.assign(document.createElement(tag), props);
  element.append(...children.filter((child) => child != null));
  return element;
}

export function svg(tag, attributes = {}, text) {
  const element = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const name in attributes) element.setAttribute(name, attributes[name]);
  if (text != null) element.textContent = text;
  return element;
}

/** A button that stays pressed: something that is on, or one of several choices. */
export function toggle(pressed, props, ...children) {
  const button = el('button', { type: 'button', ...props }, ...children);
  button.setAttribute('aria-pressed', pressed);
  return button;
}

/** A row of buttons, one of them pressed. choices: [key, text]; choose gets the key. */
export function chips(boxId, choices, chosen, choose) {
  const buttons = choices.map(([key, text]) => {
    const id = `${boxId}-${key}`;
    const onclick = () => {
      choose(key);
      $(id)?.focus({ preventScroll: true }); // the row was drawn again, so this is a new button
    };
    return toggle(chosen === key, { className: 'do', id, textContent: text, onclick });
  });
  $(boxId).replaceChildren(...buttons);
}

/** One line of a list of facts: a name, a value, and a note under it. */
export const fact = (name, value, note) =>
  el(
    'div',
    {},
    el('dt', { textContent: name }),
    el('dd', {}, value, note ? el('small', { textContent: note }) : null),
  );

/** The head of a table. */
export const tableHead = (names) =>
  el(
    'thead',
    {},
    el('tr', {}, ...names.map((name) => el('th', { scope: 'col', textContent: name }))),
  );

export const soft = (text, tag = 'p') => el(tag, { className: 'soft', textContent: text });

/** Offers data to the browser as a file to save. */
export function download(name, data) {
  const file = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
  const link = el('a', { href: URL.createObjectURL(file), download: name });
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}

/* Small choices are kept in this browser. One that refuses to keep them still shows the page. */
export function recall(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function remember(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // the choice holds until the page is closed
  }
}

export const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
export const average = (values) => values.reduce((sum, v) => sum + v, 0) / values.length;

/** The monitor sends long lists as rows under one row of names. This makes objects of them. */
export const objects = ({ columns, rows }) =>
  rows.map((row) => Object.fromEntries(columns.map((name, i) => [name, row[i]])));
