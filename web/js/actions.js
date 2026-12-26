/* Doing something on the PC from the page. Nothing here deletes, installs or changes Windows. */

import { call } from './api.js';
import { page } from './state.js';
import { $ } from './tools.js';
import { tr } from './words.js';

let busy = false;
export const isBusy = () => busy;

/** Why something was not done, in the words of the monitor. */
export const notDone = (error) => tr('It was not done: {0}', error?.message ?? error);

/**
 * Calls a tool that changes something, one at a time, and reads everything again.
 * What happens is written in the element `sayId`. Answers true when it was done.
 */
export async function run(tool, args, sayId, done) {
  if (busy) return false;
  const say = $(sayId);
  busy = true;
  say.textContent = tr('Working…');
  page.busyChanged();
  try {
    await call(tool, args);
    say.textContent = done;
    busy = false;
    await page.load();
    return true;
  } catch (error) {
    say.textContent = notDone(error);
    return false;
  } finally {
    busy = false;
    page.busyChanged();
  }
}

/** The same, for the buttons whose answer is written under Control. */
export const act = (tool, args, done) => run(tool, args, 'k-say', done);
