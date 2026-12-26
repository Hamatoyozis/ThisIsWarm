/* The buttons under Control. They open parts of Windows, or change only the monitor itself. */

import { act, notDone } from './actions.js';
import { call } from './api.js';
import { state } from './state.js';
import { $, download, el } from './tools.js';
import { tr, when } from './words.js';

const WINDOWS = [
  ['windows_security', tr('Windows Security')],
  ['windows_update', tr('Windows updates')],
  ['firewall', tr('Firewall')],
  ['data_usage', tr('Data usage')],
  ['startup_apps', tr('Startup apps')],
  ['storage', tr('Storage')],
  ['power', tr('Power and sleep')],
  ['task_manager', tr('Task Manager')],
  ['event_viewer', tr('Event Viewer')],
  ['resource_monitor', tr('Resource Monitor')],
];

const button = (name, text, onclick) =>
  el('button', { className: 'do', type: 'button', id: `k-${name}`, textContent: text, onclick });

export function drawControl() {
  $('k-note').textContent = tr(
    'The buttons open Windows settings and tools on this PC, or change only the monitor itself. A change to the PC is made in the window that opens.',
  );
  const isRecording = state.current?.pc?.recording;
  $('k-list').replaceChildren(
    muteButton(state.board?.muted_until),
    ...(isRecording ? [] : [button('report', tr('Hardware report'), saveHardwareReport)]),
    ...WINDOWS.map(([name, title]) =>
      button(name, title, () =>
        act('open_window', { window: name }, tr('{0}: the window opened on the PC.', title)),
      ),
    ),
  );
}

function muteButton(until) {
  if (until) {
    const text = tr('Notifications are muted until {0}. Turn on again', when(Date.parse(until)));
    return button('mute', text, () =>
      act('mute_notifications', { minutes: 0 }, tr('Notifications are on.')),
    );
  }
  return button('mute', tr('Mute notifications for an hour'), () =>
    act(
      'mute_notifications',
      { minutes: 60 },
      tr('Notifications are muted for an hour. The log goes on.'),
    ),
  );
}

/** What the sensors of this PC are called, for whoever adds support for such a PC. */
async function saveHardwareReport() {
  const say = $('k-say');
  say.textContent = tr('Working…');
  try {
    download('hardware-report.json', await call('get_hardware_report'));
    say.textContent = tr(
      'The report was saved in the downloads folder as {0}. It has the models of the parts and the readings of the sensors, without serial numbers, names, programs or the sensors of your own, and it was not sent anywhere.',
      'hardware-report.json',
    );
  } catch (error) {
    say.textContent = notDone(error);
  }
}
