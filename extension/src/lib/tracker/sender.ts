/**
 * Who may call the privileged service-worker handlers.
 *
 * `sender.id === chrome.runtime.id` is also true for this extension's content
 * scripts, which run inside the employer page's renderer. Only an extension page
 * that is not in a tab (the side panel) may drive tracker fills, submit, packet
 * picks, the token, or the 'sidepanel' / tracker ports.
 */
export function isExtensionPageSender(
  sender: chrome.runtime.MessageSender | undefined,
  extensionBase: string = chrome.runtime.getURL(''),
  runtimeId: string = chrome.runtime.id,
): boolean {
  if (!sender || sender.tab !== undefined) return false;
  if (sender.id !== runtimeId) return false;
  return typeof sender.url === 'string' && !!extensionBase && sender.url.startsWith(extensionBase);
}
