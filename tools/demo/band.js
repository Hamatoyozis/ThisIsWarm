/* The band at the top of the demonstration: which PC it is, and what it does. */

import { live, pc, SCENES } from './pc.js';

function el(tag, props = {}, ...children) {
  const element = Object.assign(document.createElement(tag), props);
  element.append(...children.filter((child) => child != null));
  return element;
}

function press(button, isPressed) {
  button.setAttribute('aria-pressed', isPressed);
  return button;
}

/** book holds the PCs and the languages. choose keeps a choice and opens the page again. */
export function addBand(book, choose) {
  const { say } = pc.words;
  const button = (id, textContent, onclick) =>
    el('button', { className: 'do', type: 'button', id, textContent, onclick });

  const scenes = Object.keys(SCENES).map((scene) => {
    const onclick = () => {
      live(); // until now it did the other thing
      pc.scene = scene;
      for (const other of scenes) press(other, other.id === `d-${scene}`);
    };
    return press(button(`d-${scene}`, say[scene], onclick), scene === pc.scene);
  });
  const brush = button('d-dust', say.dust, () => {
    live();
    pc.isClean = !pc.isClean;
    press(brush, pc.isClean).textContent = pc.isClean ? say.dusty : say.dust;
  });
  press(brush, false);

  const select = (id, label, chosen, options, onchoose) =>
    el(
      'span',
      {},
      el('label', { htmlFor: id, className: 'hide', textContent: label }),
      el(
        'select',
        { id, onchange: ({ target }) => onchoose(target.value) },
        ...options.map(([value, textContent]) =>
          el('option', { value, textContent, selected: value === chosen }),
        ),
      ),
    );
  const languages = book.look.languages.map(({ code, name }) => [code, name]);
  const title = el('p', {}, el('b', { textContent: say.title }), ' ', say.about);
  const row = { className: 'row', role: 'group', ariaLabel: say.does };
  document.querySelector('header').after(
    el(
      'section',
      { id: 'demo', ariaLabel: say.title },
      el(
        'div',
        { className: 'pickone' },
        title,
        select('d-pc', say.pc, pc.id, book.pcs, (id) => choose({ pc: id })),
        languages.length > 1
          ? select('d-lang', say.language, book.look.language, languages, (language) =>
              choose({ language }),
            )
          : null,
        book.repo ? el('a', { className: 'do', href: book.repo, textContent: say.get }) : null,
      ),
      el(
        'div',
        { className: 'acts' },
        el('span', { textContent: say.does }),
        el('div', row, ...scenes),
        brush,
      ),
      el('p', { className: 'small soft', textContent: say.try }),
    ),
  );
}
