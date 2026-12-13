const POLL_MS = 5000;

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** Run `task` now and every few seconds until the view is closed; skip hidden tabs. */
export async function poll(task, signal) {
  while (!signal.aborted) {
    if (!document.hidden) await task().catch((error) => console.warn(error.message));
    await sleep(POLL_MS);
  }
}

/** Wrap `draw` so it runs only when the data differs from the last call. */
export function onChange(draw) {
  let last;
  return (data) => {
    const snapshot = JSON.stringify(data);
    if (snapshot === last) return;
    last = snapshot;
    draw(data);
  };
}
