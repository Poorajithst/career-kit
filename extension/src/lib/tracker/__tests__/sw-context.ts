/**
 * Test helper: make the current global look like (or stop looking like) the
 * extension service worker, so the tracker client and token loader run.
 */
export function enterServiceWorker(): void {
  vi.stubGlobal('ServiceWorkerGlobalScope', { [Symbol.hasInstance]: () => true });
}

export function leaveServiceWorker(): void {
  vi.unstubAllGlobals();
}
