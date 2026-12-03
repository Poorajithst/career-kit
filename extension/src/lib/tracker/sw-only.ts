/**
 * The tracker token and the tracker client live in the background service
 * worker only (contract §1 "Caller"). Content scripts run
 * in the employer page's renderer and must never hold the token.
 */
export function isServiceWorkerContext(): boolean {
  const scope = (globalThis as { ServiceWorkerGlobalScope?: unknown }).ServiceWorkerGlobalScope;
  if (scope === undefined || scope === null) return false;
  try {
    return globalThis instanceof (scope as abstract new () => unknown);
  } catch {
    return false;
  }
}

export function assertServiceWorker(what: string): void {
  if (!isServiceWorkerContext()) {
    throw new Error(`${what} runs only in the extension service worker`);
  }
}
