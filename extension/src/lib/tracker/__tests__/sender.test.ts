import { isExtensionPageSender } from '../sender';

const BASE = 'chrome-extension://abcdefghijklmnopabcdefghijklmnop/';
const ID = 'abcdefghijklmnopabcdefghijklmnop';
const check = (s: chrome.runtime.MessageSender | undefined) => isExtensionPageSender(s, BASE, ID);

describe('isExtensionPageSender', () => {
  it('accepts the side panel (extension page, no tab)', () => {
    expect(check({ id: ID, url: `${BASE}sidepanel.html` })).toBe(true);
  });

  it('rejects a content script: same extension id, but it has a tab and a web URL', () => {
    const tab = { id: 4 } as chrome.tabs.Tab;
    expect(check({ id: ID, tab, url: 'https://evil.example/', frameId: 0 })).toBe(false);
  });

  it('rejects a content script even when sender.id alone would pass', () => {
    expect(check({ id: ID, url: 'https://jobs.example.com/apply' })).toBe(false);
  });

  it('rejects an extension page loaded in a tab (onboarding)', () => {
    const tab = { id: 9 } as chrome.tabs.Tab;
    expect(check({ id: ID, tab, url: `${BASE}onboarding.html` })).toBe(false);
  });

  it('rejects another extension and a missing sender', () => {
    expect(check({ id: 'other', url: 'chrome-extension://other/sidepanel.html' })).toBe(false);
    expect(check({ id: ID, url: 'chrome-extension://other/x.html' })).toBe(false);
    expect(check({ id: ID })).toBe(false);
    expect(check(undefined)).toBe(false);
  });

  it('defaults to chrome.runtime.getURL("") and chrome.runtime.id', () => {
    vi.stubGlobal('chrome', { runtime: { id: ID, getURL: (p: string) => `${BASE}${p}` } });
    try {
      expect(isExtensionPageSender({ id: ID, url: `${BASE}sidepanel.html` })).toBe(true);
      expect(isExtensionPageSender({ id: ID, url: 'https://x.example/' })).toBe(false);
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
