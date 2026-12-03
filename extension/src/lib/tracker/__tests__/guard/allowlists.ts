/**
 * Network-guard allowlists.
 *
 * Every entry is keyed by DESTINATION, not by file: a URL string is allowed
 * because of what it is, wherever it appears. A new URL, a new sink, or a
 * library upgrade that changes either one fails the guard and forces a
 * fresh review of where the extension can send data.
 */

export const TRACKER_ORIGIN = 'http://127.0.0.1:5057';
/** chrome.storage.local key of the tracker token (contract §9); never in a content script. */
export const TRACKER_TOKEN_KEY = 'mira_tracker_token';

/** Exact `extension_pages` CSP directives. Order-independent. */
export const EXPECTED_CSP: Readonly<Record<string, readonly string[]>> = {
  'default-src': ["'self'"],
  'script-src': ["'self'", "'wasm-unsafe-eval'"],
  'object-src': ["'none'"],
  'connect-src': ["'self'", TRACKER_ORIGIN],
  'img-src': ["'self'"],
  'font-src': ["'self'"],
  'style-src': ["'self'", "'unsafe-inline'"],
  'worker-src': ["'self'"],
  'frame-src': ["'none'"],
  'child-src': ["'none'"],
  'form-action': ["'none'"],
  'base-uri': ["'none'"],
};

export const EXPECTED_PERMISSIONS = [
  'activeTab',
  'tabs',
  'sidePanel',
  'storage',
  'offscreen',
  'unlimitedStorage',
  'scripting',
  'webNavigation',
  'contextMenus',
  'alarms',
] as const;

export const EXPECTED_HOST_PERMISSIONS = ['<all_urls>', `${TRACKER_ORIGIN}/*`] as const;

export const EXPECTED_WEB_ACCESSIBLE_RESOURCES = [
  {
    resources: ['models/unified/*', 'models/unified/onnx/*', 'assets/*.ttf'],
    matches: ['<all_urls>'],
  },
] as const;

/** Manifest keys that open an external surface or change the extension identity. */
export const FORBIDDEN_MANIFEST_KEYS = [
  'externally_connectable',
  'sandbox',
  'update_url',
  'key',
  'oauth2',
  'optional_permissions',
  'optional_host_permissions',
  'chrome_url_overrides',
] as const;

/**
 * URL literals allowed in `src/`. Value = why it cannot reach the network.
 * The tracker origin is allowed only in the tracker client (see rules.ts).
 */
export const SRC_URL_ALLOWLIST: Readonly<Record<string, string>> = {
  'https://buymeacoffee.com/hyunwk': 'user-click <a target=_blank> link',
  'https://chromewebstore.google.com/detail/nmanfejonnmcnldcpbjhcglbbhdglbpa':
    'CWS_URL, user-click link',
  'https://linkedin.com/in/...': 'input placeholder',
  'https://github.com/...': 'input placeholder',
  'https://x.com/...': 'input placeholder',
  'https://...': 'input placeholder',
  'https://linkedin.com/in/mira-lewandowski': 'demo profile value',
  'https://github.com/mira-lewandowski': 'demo profile value',
  'https://miralew.dev': 'demo profile value',
  'https://${url.replace(/^': 'resume-heuristics prefix on parsed text, never fetched',
  'https://github.com/hyunwoo312/mira': 'Settings → About upstream credit, user-click link',
};

/** URL literals allowed in the built `dist/` (JS, MJS, HTML, CSS). */
export const BUNDLE_URL_ALLOWLIST: Readonly<Record<string, string>> = {
  ...SRC_URL_ALLOWLIST,
  'https://${e.replace(/^': 'resume-heuristics prefix (minified)',
  // transformers.js defaults, unreachable: remote models are off and the CSP allows no remote host
  'https://huggingface.co/': 'transformers env.remoteHost, dead with allowRemoteModels=false',
  'https://cdn.jsdelivr.net/npm/@huggingface/transformers@${i.env.version}/dist/':
    'transformers default wasmPaths, overwritten by classifier.ts; blocked by CSP',
  // error-message / comment links
  'https://huggingface.co/docs/transformers.js/guides/node-audio-processing.': 'error text',
  'https://huggingface.co/docs/transformers/main/en/chat_templating': 'error text',
  'https://github.com/huggingface/transformers.js/issues/new/choose': 'error text',
  'https://gist.github.com/hollance/42e32852f24243b748ae6bc1f985b13a': 'warning text',
  'https://developer.mozilla.org/en-US/docs/Web/API/Cache': 'error text',
  'https://web.dev/cross-origin-isolation-guide/': 'ORT warning text',
  'https://react.dev/errors/': 'React error-decoder text',
  'https://rolldown.rs/in-depth/bundling-cjs#require-external-modules': 'bundler error text',
  'https://tailwindcss.com': 'licence comment',
  'http://www.apache.org/licenses/LICENSE-2.0': 'licence comment',
  // XML / schema namespaces and URL-parsing templates
  'http://www.w3.org/1998/Math/MathML': 'namespace',
  'http://www.w3.org/1999/XSL/Transform': 'namespace',
  'http://www.w3.org/1999/xhtml': 'namespace',
  'http://www.w3.org/1999/xlink': 'namespace',
  'http://www.w3.org/2000/09/xmldsig#': 'namespace',
  'http://www.w3.org/2000/svg': 'namespace',
  'http://www.w3.org/XML/1998/namespace': 'namespace',
  'http://ns.adobe.com/xdp/': 'pdfjs XFA namespace',
  'http://ns.adobe.com/xdp/pdf/': 'pdfjs XFA namespace',
  'http://ns.adobe.com/xfdf/': 'pdfjs XFA namespace',
  'http://ns.adobe.com/xmpmeta/': 'pdfjs XMP namespace',
  'http://www.xfa.org/schema/xci/': 'pdfjs XFA namespace',
  'http://www.xfa.org/schema/xdc/': 'pdfjs XFA namespace',
  'http://www.xfa.org/schema/xfa-connection-set/': 'pdfjs XFA namespace',
  'http://www.xfa.org/schema/xfa-data/': 'pdfjs XFA namespace',
  'http://www.xfa.org/schema/xfa-data/1.0/': 'pdfjs XFA namespace',
  'http://www.xfa.org/schema/xfa-form/': 'pdfjs XFA namespace',
  'http://www.xfa.org/schema/xfa-locale-set/': 'pdfjs XFA namespace',
  'http://www.xfa.org/schema/xfa-source-set/': 'pdfjs XFA namespace',
  'http://www.xfa.org/schema/xfa-template/': 'pdfjs XFA namespace',
  'http://json-schema.org/draft-04/schema#': 'zod $schema value',
  'http://json-schema.org/draft-07/schema#': 'zod $schema value',
  'https://json-schema.org/draft/2020-12/schema': 'zod $schema value',
  'http://${e}': 'pdfjs URL-parsing template',
  'http://[${e}]': 'zod IPv6 URL template',
  'http://[${n.value}]': 'zod IPv6 URL template',
  'http://example.com': 'pdfjs URL-parsing example',
  'https://foo.bar': 'pdfjs URL-parsing example',
  // the tracker (service worker only; never in content scripts, see rules.ts)
  [TRACKER_ORIGIN]: 'local tracker',
};

/**
 * Pinned sink counts in the bundles the CSP does not fully govern. Current hits
 * are React DOM internals in content.js (createElement('link'|'script') for
 * resource hoisting, img.src copy, form `.action` state, error text mentioning
 * form.submit()) and the onboarding tabs.create in background.js. Any change in
 * a count fails the guard; re-audit, then update the pin.
 */
export const BUNDLE_SINK_PINS: Readonly<Record<string, Readonly<Record<string, number>>>> = {
  // The tracker client's one `fetch(\`${TRACKER_ORIGIN}/api/v1...\`)` (source guard pins the
  // destination; CSP connect-src allows only 'self' and the tracker). Nothing else.
  'background.js': { tabsCreateOrUpdate: 1, fetch: 1, fetchWord: 1 },
  'content-scripts/content.js': {
    submit: 2,
    createRemoteElement: 10,
    srcAssign: 1,
    actionAssign: 2,
    // React DOM attribute writes and innerHTML handling (dangerouslySetInnerHTML, SVG)
    setAttribute: 17,
    htmlInjection: 5,
  },
  'content-scripts/page-script.js': { setAttribute: 1 },
};
