/* Where the data comes from: the monitor on this PC, or the demonstration on a web site. */

/** Set by tools/demo/demo.js, which plays an imaginary PC. */
const demo = window.warmDemo;
export const isDemo = Boolean(demo);

/** Calls one tool of the monitor. They are the same tools that an AI agent gets over MCP. */
export async function call(tool, args = {}) {
  if (demo) return demo.call(tool, args);
  const response = await fetch(`/api/tool/${tool}`, {
    method: 'POST',
    cache: 'no-store',
    headers: { 'Content-Type': 'application/json', 'X-ThisIsWarm': '1' },
    body: JSON.stringify(args),
  });
  const answer = await response.json();
  if (!response.ok) throw new Error(answer.error);
  return answer;
}

async function readLook() {
  try {
    if (demo) return await demo.look();
    const response = await fetch('/api/look?texts=1', { cache: 'no-store' });
    return response.ok ? await response.json() : null;
  } catch {
    return null; // English and the first theme
  }
}

/** Language, colours and 3D model. Everything waits for it, so nothing has to be drawn twice. */
export const firstLook = await readLook();
