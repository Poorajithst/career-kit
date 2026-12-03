/**
 * Network-guard rules. Pure functions over
 * text and manifest objects so they can be run against the real tree, the
 * built bundle, and the negative fixtures in ../fixtures/network-guard-probes.
 */
import {
  BUNDLE_SINK_PINS,
  BUNDLE_URL_ALLOWLIST,
  EXPECTED_CSP,
  EXPECTED_HOST_PERMISSIONS,
  EXPECTED_PERMISSIONS,
  EXPECTED_WEB_ACCESSIBLE_RESOURCES,
  FORBIDDEN_MANIFEST_KEYS,
  SRC_URL_ALLOWLIST,
  TRACKER_ORIGIN,
  TRACKER_TOKEN_KEY,
} from './allowlists';

export interface Violation {
  rule: string;
  file: string;
  detail: string;
}

export const CLASSIFIER = 'src/lib/ml/classifier.ts';
export const TRACKER_CLIENT = 'src/lib/tracker/client.ts';
export const TRACKER_TOKEN_MODULE = 'src/lib/tracker/token.ts';

/** `url(` with a remote scheme or a protocol-relative target (CSS in .css files, inline styles, strings). */
const CSS_REMOTE_URL =
  /(?<![\w$.])url\(\s*['"`]?\s*(?:[hH][tT][tT][pP][sS]?:|[wW][sS][sS]?:|[fF][tT][pP]:|\/\/)/g;
/** Protocol-relative URL in a string, template, call or attribute value: resolves to the page's scheme. */
const PROTOCOL_RELATIVE = /['"`(=]\/\/[a-z0-9-]+(?:\.[a-z0-9-]+)+/gi;
/** Content-script entry points (they run in the employer page's renderer). */
const CONTENT_ENTRY = /^src\/entrypoints\/(?:content\.ts|[\w-]+\.content\.tsx?)$/;
const TRACKER_SECRET_IMPORT =
  /from\s+['"](?:@\/lib\/tracker|(?:\.{1,2}\/)+(?:lib\/)?tracker)\/(?:token|client|schemas|sw-only)['"]/g;

const URL_TOKEN = /\b(?:https?|wss?):\/\/[^\s'"`<>)\\]*/g;

interface SinkRule {
  id: string;
  pattern: RegExp;
  /** Return true when this match is an allowed destination. */
  allow?: (match: RegExpExecArray, text: string, file: string) => boolean;
}

function identifierFromGetUrl(text: string, name: string): boolean {
  const decl = new RegExp(`const\\s+${name}\\s*=\\s*chrome\\.runtime\\.getURL\\(\\s*MODEL_PATH\\b`);
  return decl.test(text);
}

/** classifier.ts: only `fetch(<id>)` where `<id> = chrome.runtime.getURL(MODEL_PATH ...)`. */
function allowedFetch(m: RegExpExecArray, text: string, file: string): boolean {
  const rest = text.slice(m.index + m[0].length);
  if (file === CLASSIFIER) {
    if (!/const MODEL_PATH = '\/models\/unified\/';/.test(text)) return false;
    if (/^\s*chrome\.runtime\.getURL\(\s*MODEL_PATH\b/.test(rest)) return true;
    const arg = /^\s*([A-Za-z_$][\w$]*)\s*\)/.exec(rest);
    return !!arg && identifierFromGetUrl(text, arg[1]!);
  }
  if (file === TRACKER_CLIENT) {
    const declared = text.includes(`const TRACKER_ORIGIN = '${TRACKER_ORIGIN}'`);
    return declared && /^\s*(?:`\$\{TRACKER_ORIGIN\}|TRACKER_ORIGIN\b)/.test(rest);
  }
  return false;
}

/** `a.href = url` is allowed only when `url` is a `URL.createObjectURL(...)` result (downloads). */
function allowedHrefAssign(m: RegExpExecArray, text: string): boolean {
  if (m[1] !== 'href') return false;
  const rhs = /^\s*([A-Za-z_$][\w$]*)\s*;/.exec(text.slice(m.index + m[0].length));
  if (!rhs) return false;
  return new RegExp(`const\\s+${rhs[1]}\\s*=\\s*URL\\.createObjectURL\\(`).test(text);
}

const ALLOWED_TAB_ARGS = [
  "{ url: 'chrome://extensions/shortcuts' }",
  '{ url: getOnboardingUrl() }',
];

export const SOURCE_SINKS: readonly SinkRule[] = [
  { id: 'fetchCall', pattern: /\bfetch\s*\(/g, allow: allowedFetch },
  { id: 'fetchAlias', pattern: /\bfetch\b(?!\s*\()(?![ \t]+[A-Za-z])/g },
  { id: 'fetchAlias', pattern: /(?:[=:(,[]|\breturn|=>)\s*fetch\b(?!\s*\()/g },
  {
    id: 'computedGlobal',
    pattern: /\b(?:window|self|globalThis|top|parent|frames)\s*\[|\bReflect\s*\.\s*get\s*\(/g,
  },
  {
    id: 'computedGlobal',
    // `(globalThis as X)[...]` and property names built by concatenation: `['fe' + 'tch']`
    pattern:
      /\b(?:window|self|globalThis|top|parent|frames)\b[^;\n]{0,80}?\)\s*\[|\[\s*['"`][^'"`\n]*['"`]\s*\+/g,
  },
  { id: 'xhr', pattern: /\bXMLHttpRequest\b/g },
  { id: 'webSocket', pattern: /\bWebSocket\b/g },
  { id: 'eventSource', pattern: /\bEventSource\b/g },
  { id: 'sendBeacon', pattern: /\bsendBeacon\b/g },
  { id: 'importScripts', pattern: /\bimportScripts\b/g },
  { id: 'dynamicImport', pattern: /\bimport\s*\(\s*(?!['"][^'"`$]+['"]\s*\))/g },
  { id: 'remoteImport', pattern: /\bimport\s*\(\s*['"`](?:https?:|\/\/)/g },
  { id: 'evalLike', pattern: /\beval\s*\(|\bnew\s+Function\s*\(|\bsetTimeout\s*\(\s*['"`]/g },
  {
    id: 'urlAssign',
    pattern: /\.(src|srcset|srcdoc|href|action|formAction|poster|ping)\s*=(?!=)/g,
    allow: allowedHrefAssign,
  },
  {
    id: 'urlAttribute',
    pattern: /setAttribute\(\s*['"`](?:src|srcset|href|action|formaction|poster|data)['"`]/g,
  },
  {
    id: 'createRemoteElement',
    pattern:
      /createElement(?:NS)?\(\s*(?:[^,)]*,\s*)?['"`](?:img|image|script|link|iframe|frame|form|object|embed|video|audio|source|track|portal)['"`]/gi,
  },
  {
    id: 'jsxRemoteElement',
    pattern: /<(?:img|link|iframe|object|embed|video|audio|source|portal)\b|<form\b[^>]*\baction=/g,
  },
  {
    id: 'scriptTag',
    pattern: /<script\b[^>]*>/g,
    allow: (m) => /^<script type="module" src="\.\/main\.tsx?">$/.test(m[0]),
  },
  { id: 'newRequestObject', pattern: /\bnew\s+(?:Image|Audio|Worker|SharedWorker|Request)\s*\(/g },
  { id: 'formSubmit', pattern: /\.(?:submit|requestSubmit)\s*\(/g },
  {
    id: 'windowOpen',
    pattern: /\b(?:window|self|globalThis|top|parent)\s*\.\s*open\s*\(/g,
    allow: (m, text) => text.slice(m.index + m[0].length).startsWith('CWS_URL,'),
  },
  {
    id: 'tabsNavigate',
    pattern: /\b(?:tabs\s*\.\s*(?:create|update)|windows\s*\.\s*create)\s*\(/g,
    allow: (m, text) => {
      const rest = text.slice(m.index + m[0].length);
      return ALLOWED_TAB_ARGS.some((a) => rest.startsWith(a + ')'));
    },
  },
  { id: 'extensionMessage', pattern: /\bruntime\s*\.\s*(?:sendMessage|connect)\s*\(\s*(?![{)])/g },
  { id: 'nativeMessage', pattern: /\b(?:sendNativeMessage|connectNative)\b/g },
  {
    id: 'navigate',
    pattern:
      /\blocation\s*\.\s*(?:assign|replace)\s*\(|\blocation\s*\.\s*href\s*=(?!=)|\b(?:window|document|self)\s*\.\s*location\s*=(?!=)/g,
  },
  {
    // a bare `location = url` (global), unless it is a declared local of that name
    id: 'navigate',
    pattern: /(?<![.\w$])location\s*=(?!=)/g,
    allow: (m, text) =>
      /\b(?:let|const|var)\s+$/.test(text.slice(Math.max(0, m.index - 10), m.index)) ||
      /\b(?:let|var)\s+location\b/.test(text),
  },
  // bare `open(url)` (window.open without the prefix); `open(?:` inside a regex is not a call
  { id: 'bareOpen', pattern: /(?<![.\w$'"`])open\s*\((?!\?)/g },
  {
    id: 'htmlInjection',
    pattern:
      /\b(?:innerHTML|outerHTML)\s*=(?!=)|\binsertAdjacentHTML\s*\(|\bdocument\s*\.\s*write(?:ln)?\s*\(/g,
  },
  { id: 'cssRemoteUrl', pattern: CSS_REMOTE_URL },
  { id: 'protocolRelativeUrl', pattern: PROTOCOL_RELATIVE },
];

function sinkViolations(file: string, text: string, rules: readonly SinkRule[]): Violation[] {
  const out: Violation[] = [];
  for (const rule of rules) {
    const re = new RegExp(rule.pattern.source, rule.pattern.flags);
    for (let m = re.exec(text); m; m = re.exec(text)) {
      if (rule.allow?.(m, text, file)) continue;
      const line = text.slice(0, m.index).split('\n').length;
      out.push({ rule: rule.id, file: `${file}:${line}`, detail: m[0] });
    }
  }
  return out;
}

export function urlTokens(text: string): string[] {
  return text.match(URL_TOKEN) ?? [];
}

/** Scan one `src/` file (path relative to the project root, `/` separators). */
export function scanSource(file: string, text: string): Violation[] {
  const out = sinkViolations(file, text, SOURCE_SINKS);
  for (const url of urlTokens(text)) {
    const trackerOk = url === TRACKER_ORIGIN && file === TRACKER_CLIENT;
    if (!trackerOk && !(url in SRC_URL_ALLOWLIST)) {
      out.push({ rule: 'urlLiteral', file, detail: url });
    }
  }
  // the token storage key lives only in the token module (service worker + settings)
  if (text.includes(TRACKER_TOKEN_KEY) && file !== TRACKER_TOKEN_MODULE) {
    out.push({ rule: 'trackerTokenKey', file, detail: TRACKER_TOKEN_KEY });
  }
  if (CONTENT_ENTRY.test(file)) {
    for (const m of text.match(TRACKER_SECRET_IMPORT) ?? []) {
      out.push({ rule: 'contentImportsTracker', file, detail: m });
    }
  }
  return out;
}

export function parseCsp(csp: string): Map<string, string[]> {
  const map = new Map<string, string[]>();
  for (const part of csp.split(';')) {
    const [name, ...sources] = part.trim().split(/\s+/).filter(Boolean);
    if (name) map.set(name.toLowerCase(), sources);
  }
  return map;
}

function sameSet(a: readonly unknown[], b: readonly unknown[]): boolean {
  return a.length === b.length && new Set(a).size === a.length && a.every((x) => b.includes(x));
}

export function checkCsp(csp: unknown): Violation[] {
  const v = (detail: string): Violation => ({ rule: 'csp', file: 'manifest', detail });
  if (typeof csp !== 'string') return [v('extension_pages CSP missing')];
  const parsed = parseCsp(csp);
  const out: Violation[] = [];
  for (const [name, expected] of Object.entries(EXPECTED_CSP)) {
    const got = parsed.get(name);
    if (!got || !sameSet(got, expected)) {
      out.push(v(`${name} is [${got?.join(' ') ?? 'missing'}], expected [${expected.join(' ')}]`));
    }
  }
  for (const name of parsed.keys()) {
    if (!(name in EXPECTED_CSP)) out.push(v(`unexpected directive ${name}`));
  }
  return out;
}

/** Check a manifest object: the `manifest` block of wxt.config.ts, or the built manifest.json. */
export function checkManifest(manifest: Record<string, unknown>): Violation[] {
  const v = (rule: string, detail: string): Violation => ({ rule, file: 'manifest', detail });
  const out: Violation[] = [];
  const perms = (manifest.permissions ?? []) as unknown[];
  if (!sameSet(perms, EXPECTED_PERMISSIONS)) out.push(v('permissions', JSON.stringify(perms)));
  const hosts = (manifest.host_permissions ?? []) as unknown[];
  if (!sameSet(hosts, EXPECTED_HOST_PERMISSIONS)) {
    out.push(v('hostPermissions', JSON.stringify(hosts)));
  }
  for (const key of FORBIDDEN_MANIFEST_KEYS) {
    if (key in manifest) out.push(v('forbiddenKey', key));
  }
  const csp = (manifest.content_security_policy ?? {}) as Record<string, unknown>;
  const cspKeys = Object.keys(csp);
  if (!sameSet(cspKeys, ['extension_pages'])) out.push(v('csp', `keys ${cspKeys.join(',')}`));
  out.push(...checkCsp(csp.extension_pages));
  const war = JSON.stringify(manifest.web_accessible_resources ?? null);
  if (war !== JSON.stringify(EXPECTED_WEB_ACCESSIBLE_RESOURCES)) out.push(v('war', war));
  const cs = manifest.content_scripts as unknown[] | undefined;
  if (cs !== undefined && cs.length > 0) out.push(v('contentScripts', JSON.stringify(cs)));
  return out;
}

export const BUNDLE_SINKS: Readonly<Record<string, RegExp>> = {
  fetch: /\bfetch\s*\(/g,
  xhr: /XMLHttpRequest/g,
  webSocket: /\bWebSocket\b/g,
  eventSource: /\bEventSource\b/g,
  sendBeacon: /sendBeacon/g,
  importScripts: /importScripts/g,
  newRequestObject: /\bnew\s+(?:Image|Audio|Worker|SharedWorker|Request)\b/g,
  submit: /\.(?:submit|requestSubmit)\s*\(/g,
  windowOpen: /\bwindow\.open\s*\(/g,
  tabsCreateOrUpdate: /tabs\.(?:create|update)\s*\(/g,
  createRemoteElement:
    /createElement(?:NS)?\(\s*(?:[^,)]*,\s*)?["'`](?:img|script|link|iframe|form|object|embed)["'`]/g,
  extensionIdMessage: /(?:sendMessage|connect)\(\s*["'`][a-p]{32}["'`]/g,
  srcAssign: /\.src\s*=(?!=)/g,
  hrefAssign: /\.href\s*=(?!=)/g,
  actionAssign: /\.action\s*=(?!=)/g,
  evalLike: /\beval\s*\(|new Function\s*\(/g,
  navigate: /location\.(?:assign|replace)\s*\(|location\.href\s*=(?!=)/g,
  // minified or indirect forms
  fetchWord: /\bfetch\b/g,
  setAttribute: /setAttribute\(/g,
  htmlInjection: /innerHTML|outerHTML|insertAdjacentHTML|document\.write/g,
  locationAssign: /\blocation\s*=(?!=)/g,
  ping: /\.ping\s*=(?!=)/g,
  bareOpen: /(?<![.\w$'"`])open\s*\((?!\?)/g,
};

/** Scan one built file (path relative to `dist/`). */
export function scanBundleFile(file: string, text: string): Violation[] {
  const out: Violation[] = [];
  for (const url of urlTokens(text)) {
    if (!(url in BUNDLE_URL_ALLOWLIST)) out.push({ rule: 'bundleUrl', file, detail: url });
  }
  const isContentScript = file.startsWith('content-scripts/');
  if (isContentScript && text.includes(TRACKER_ORIGIN.replace('http://', ''))) {
    out.push({ rule: 'trackerInContentScript', file, detail: 'tracker origin in content script' });
  }
  if (isContentScript && text.includes(TRACKER_TOKEN_KEY)) {
    out.push({ rule: 'trackerTokenInContentScript', file, detail: 'token key in content script' });
  }
  for (const m of text.match(CSS_REMOTE_URL) ?? []) {
    out.push({ rule: 'cssRemoteUrl', file, detail: m });
  }
  if (isContentScript || file === 'background.js') {
    for (const m of text.match(PROTOCOL_RELATIVE) ?? []) {
      out.push({ rule: 'protocolRelativeUrl', file, detail: m });
    }
  }
  const pins = BUNDLE_SINK_PINS[file];
  if (pins === undefined && (isContentScript || file === 'background.js')) {
    out.push({ rule: 'unpinnedBundle', file, detail: 'new SW/content-script bundle; pin it' });
  }
  if (pins !== undefined) {
    for (const [id, pattern] of Object.entries(BUNDLE_SINKS)) {
      const count = (text.match(new RegExp(pattern.source, pattern.flags)) ?? []).length;
      const pinned = pins[id] ?? 0;
      if (count !== pinned) out.push({ rule: `sink:${id}`, file, detail: `${count} != ${pinned}` });
    }
  }
  return out;
}
