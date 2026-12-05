/**
 * Which frames of a tab may receive DETECT_FORM / FILL (fork addition).
 *
 * Profile data, resume and answers go only to the top frame, to frames with the
 * top frame's origin, or to frames on a known ATS host. Any other frame (chat
 * widget, ad, newsletter form, hostile iframe) is never probed and never filled.
 */
import type { Ats } from './types';

/** Hostname suffixes of ATS / employer career hosts whose iframes may be filled (https only). */
export const ATS_HOST_SUFFIXES: readonly string[] = [
  'greenhouse.io',
  'lever.co',
  'ashbyhq.com',
  'myworkdayjobs.com',
  'myworkday.com',
  'icims.com',
  'eightfold.ai',
  'amazon.jobs',
  'careers.microsoft.com',
  'careers.google.com',
];

/** google.com hosts only count under these career paths. */
const GOOGLE_HOSTS = ['google.com', 'www.google.com'];
const GOOGLE_CAREER_PATHS = ['/about/careers/', '/careers/'];

/** Upstream DETECT_FORM selector: form fields plus file inputs. */
export const FORM_FIELD_SELECTOR = 'form input, form select, form textarea, input[type="file"]';

/** Count form fields for DETECT_FORM. Hidden inputs never count (`.type` is normalised). */
export function countFormFields(root: Document | Element): number {
  return Array.from(root.querySelectorAll(FORM_FIELD_SELECTOR)).filter(
    (el) => !(el instanceof HTMLInputElement && el.type === 'hidden'),
  ).length;
}

export interface FrameInfo {
  frameId: number;
  parentFrameId?: number;
  url?: string;
  /** From `webNavigation.getAllFrames`; DETECT_FORM and FILL are pinned to it, so a frame that navigates in between gets nothing. */
  documentId?: string;
}

export interface FrameDetection {
  hasForm?: boolean;
  isTop?: boolean;
  /** Visible form fields in the frame (upstream DETECT_FORM reply). */
  formElements?: number;
  /** The frame's own `self.origin`, read by the content script. */
  origin?: string;
  href?: string;
}

export interface FrameChoice {
  /** Frame to send FILL to, or null when no allowed frame has a form. */
  frameId: number | null;
  /** The vetted document in that frame; FILL goes only to it. */
  documentId?: string;
  /** Origins of frames that were not probed or filled. */
  blockedOrigins: string[];
}

/**
 * Tracker path: the packet a fill is for. A cross-origin frame must be on the
 * packet's apply_url origin or on its own ATS's hosts; the generic ATS list is not used.
 */
export interface FrameBinding {
  applyUrl: string;
  ats: Ats;
}

/** Hosts each packet ATS serves application frames from (https only). */
export const PACKET_ATS_HOSTS: Readonly<Record<Ats, readonly string[]>> = {
  greenhouse: ['greenhouse.io'],
  lever: ['lever.co'],
  ashby: ['ashbyhq.com'],
  workday: ['myworkdayjobs.com', 'myworkday.com', 'myworkdaysite.com'],
  icims: ['icims.com'],
  eightfold: ['eightfold.ai', 'careers.microsoft.com'],
  google: ['careers.google.com'],
  amazon: ['amazon.jobs'],
  other: [],
};

/** `tabs.sendMessage` options: the frame, pinned to the vetted document when known. */
export function frameSendOptions(
  frameId: number,
  documentId: string | undefined,
): { frameId: number; documentId?: string } {
  return documentId === undefined ? { frameId } : { frameId, documentId };
}

/**
 * The frame's real origin and URL, for the DETECT_FORM reply. The content
 * script's isolated world reads them; page JS cannot change `self.origin`.
 */
export function frameIdentity(scope: { origin: string; location: { href: string } } = self): {
  origin: string;
  href: string;
} {
  return { origin: String(scope.origin), href: String(scope.location.href).slice(0, 2048) };
}

const MAX_SHOWN_ORIGIN = 200;

/** A blocked origin as shown to the user: data:/blob:/filesystem: by scheme only, capped. */
function displayOrigin(value: string): string {
  const scheme = /^(data|blob|filesystem|javascript):/i.exec(value);
  if (scheme) return `${scheme[1]!.toLowerCase()}:`;
  return value.length > MAX_SHOWN_ORIGIN ? `${value.slice(0, MAX_SHOWN_ORIGIN - 1)}…` : value;
}

/** Is this cross-origin URL one the fill may go to: the packet's, or (no packet) any ATS. */
function foreignAllowed(url: URL, binding: FrameBinding | undefined): boolean {
  if (!binding) return isAtsUrl(url);
  if (url.protocol !== 'https:') return false;
  if (url.origin === safeOrigin(binding.applyUrl)) return true;
  const host = url.hostname.toLowerCase();
  return PACKET_ATS_HOSTS[binding.ats].some((suffix) => hostMatches(host, suffix));
}

function safeOrigin(raw: string): string | undefined {
  try {
    return new URL(raw).origin;
  } catch {
    return undefined;
  }
}

/**
 * A non-top frame's reported origin is acceptable only when it is a real (not
 * opaque) origin equal to the top frame's, or one `foreignAllowed` admits.
 */
function reportedOriginAllowed(
  origin: unknown,
  topOrigin: string | undefined,
  binding?: FrameBinding,
): boolean {
  if (typeof origin !== 'string' || origin === 'null' || origin === '') return false;
  let url: URL;
  try {
    url = new URL(origin);
  } catch {
    return false;
  }
  if (url.origin !== origin) return false;
  return (
    (!!topOrigin && topOrigin !== 'null' && origin === topOrigin) || foreignAllowed(url, binding)
  );
}

function hostMatches(host: string, suffix: string): boolean {
  return host === suffix || host.endsWith(`.${suffix}`);
}

export function isAtsUrl(url: URL): boolean {
  if (url.protocol !== 'https:') return false;
  const host = url.hostname.toLowerCase();
  if (ATS_HOST_SUFFIXES.some((suffix) => hostMatches(host, suffix))) return true;
  const path = url.pathname.toLowerCase();
  return GOOGLE_HOSTS.includes(host) && GOOGLE_CAREER_PATHS.some((p) => path.startsWith(p));
}

/** A frame's effective URL: about:blank / about:srcdoc frames inherit their parent's. */
function effectiveUrl(frame: FrameInfo, byId: Map<number, FrameInfo>, depth = 0): URL | null {
  const raw = frame.url ?? '';
  if (raw === '' || /^about:/i.test(raw)) {
    const parent = frame.parentFrameId !== undefined ? byId.get(frame.parentFrameId) : undefined;
    return parent && parent !== frame && depth < 16 ? effectiveUrl(parent, byId, depth + 1) : null;
  }
  try {
    return new URL(raw);
  } catch {
    return null;
  }
}

/**
 * URL pre-filter. A non-top frame is allowed only when its own URL passes (same origin
 * as the top, or `foreignAllowed`) AND every frame above it is allowed: an ATS
 * page inside an ad iframe is refused. A frame whose parent is unknown is refused.
 */
export function partitionFrames(
  frames: readonly FrameInfo[],
  binding?: FrameBinding,
): {
  allowed: FrameInfo[];
  blockedOrigins: string[];
  topOrigin?: string;
} {
  const byId = new Map(frames.map((f) => [f.frameId, f]));
  const top = byId.get(0);
  const topOrigin = top ? effectiveUrl(top, byId)?.origin : undefined;
  const ownOk = (frame: FrameInfo): boolean => {
    const url = effectiveUrl(frame, byId);
    if (!url) return false;
    const same = !!topOrigin && topOrigin !== 'null' && url.origin === topOrigin;
    return same || foreignAllowed(url, binding);
  };
  const memo = new Map<number, boolean>();
  const ok = (frame: FrameInfo, depth = 0): boolean => {
    if (frame.frameId === 0) return true;
    const known = memo.get(frame.frameId);
    if (known !== undefined) return known;
    const parent = frame.parentFrameId !== undefined ? byId.get(frame.parentFrameId) : undefined;
    const result =
      ownOk(frame) && !!parent && parent !== frame && depth < 32 && ok(parent, depth + 1);
    memo.set(frame.frameId, result);
    return result;
  };
  const allowed: FrameInfo[] = [];
  const blocked = new Set<string>();
  for (const frame of frames) {
    if (ok(frame)) {
      allowed.push(frame);
      continue;
    }
    const url = effectiveUrl(frame, byId);
    blocked.add(
      displayOrigin(url && url.origin !== 'null' ? url.origin : (frame.url ?? 'unknown')),
    );
  }
  return { allowed, blockedOrigins: [...blocked], topOrigin };
}

type Detections = Map<number, FrameDetection>;

/** Upstream's order: the first non-top frame with a form, else the top frame. */
function upstreamChoice(candidates: readonly FrameInfo[]): FrameInfo | null {
  return candidates.find((f) => f.frameId !== 0) ?? candidates.find((f) => f.frameId === 0) ?? null;
}

/** An apply_url like `employer.com/careers?gh_jid=…`: the form lives in the ATS embed. */
const ATS_QUERY_ID = /[?&](?:gh_jid|ashby_jid)=/i;

/**
 * No packet (a non-tracker PURA fill): upstream's order, unchanged. With
 * a packet, the packet says where the application lives:
 * - when the top page is not the packet's apply_url origin, or the apply_url is an
 *   employer page that embeds the ATS (`gh_jid` / `ashby_jid`), the packet's frames
 *   (cross-origin, on its apply_url origin or its ATS hosts) come first, ahead of any
 *   top form (a newsletter, job filter or login box);
 * - when the apply_url is the top page itself, the top/same-origin form comes first.
 * Either way, if that group has no form, upstream's order over all vetted frames.
 */
function chooseFrame(
  candidates: readonly FrameInfo[],
  dets: Detections,
  topOrigin: string | undefined,
  binding: FrameBinding | undefined,
): FrameInfo | null {
  if (!binding) return upstreamChoice(candidates);
  const origin = (f: FrameInfo) => (f.frameId === 0 ? topOrigin : dets.get(f.frameId)?.origin);
  const applyOrigin = safeOrigin(binding.applyUrl);
  const own = (f: FrameInfo) => f.frameId === 0 || origin(f) === topOrigin;
  const packetFirst = topOrigin !== applyOrigin || ATS_QUERY_ID.test(binding.applyUrl);
  const first = packetFirst
    ? candidates.filter((f) => !own(f) && foreignAllowed(new URL(origin(f)!), binding))
    : candidates.filter(own);
  return upstreamChoice(first) ?? upstreamChoice(candidates);
}

/** Every allowed frame is probed (read-only DETECT_FORM), pinned to its documentId. */
async function detectAll(
  allowed: readonly FrameInfo[],
  detect: (frameId: number, documentId?: string) => Promise<FrameDetection | undefined>,
): Promise<Detections> {
  const dets: Detections = new Map();
  for (const frame of allowed) {
    try {
      const det = await detect(frame.frameId, frame.documentId);
      if (det) dets.set(frame.frameId, det);
    } catch {
      // frame without the content script (restricted frame): never vetted
    }
  }
  return dets;
}

/**
 * Frame choice. Every allowed frame is probed; a non-top frame is then vetted on the
 * origin its content script reports (an about:blank frame's origin is its
 * navigation initiator's, not its parent's), and so is every frame above it.
 *
 * Among vetted frames with a form, `chooseFrame` picks: upstream's order with no
 * packet; the packet's own frame first with one.
 */
export async function pickFillFrame(
  frames: readonly FrameInfo[],
  detect: (frameId: number, documentId?: string) => Promise<FrameDetection | undefined>,
  binding?: FrameBinding,
): Promise<FrameChoice> {
  const { allowed, blockedOrigins, topOrigin } = partitionFrames(frames, binding);
  const blocked = new Set(blockedOrigins);
  const dets = await detectAll(allowed, detect);
  const byId = new Map(frames.map((f) => [f.frameId, f]));
  const vetted = (frame: FrameInfo, depth = 0): boolean => {
    if (frame.frameId === 0) return true;
    const det = dets.get(frame.frameId);
    if (!det || !reportedOriginAllowed(det.origin, topOrigin, binding)) return false;
    const parent = frame.parentFrameId !== undefined ? byId.get(frame.parentFrameId) : undefined;
    return !!parent && depth < 32 && vetted(parent, depth + 1);
  };
  const candidates: FrameInfo[] = [];
  for (const frame of allowed) {
    const det = dets.get(frame.frameId);
    if (!det) continue;
    if (!vetted(frame)) {
      blocked.add(displayOrigin(typeof det.origin === 'string' ? det.origin : 'unknown'));
      continue;
    }
    if (det.hasForm) candidates.push(frame);
  }
  const best = chooseFrame(candidates, dets, topOrigin, binding);
  const out: FrameChoice = { frameId: best?.frameId ?? null, blockedOrigins: [...blocked] };
  if (best?.documentId !== undefined) out.documentId = best.documentId;
  return out;
}

export function thirdPartyFrameWarning(origins: readonly string[]): string {
  return `The form may be in a third-party frame (${origins.join(', ')}); not filled.`;
}

export interface BlockedFrameLog {
  field: string;
  value: string;
  status: 'skipped';
  skipReason: string;
}

/** Fill-log entries (side panel "skipped") for third-party frames left alone. */
export function blockedFrameLogs(origins: readonly string[]): BlockedFrameLog[] {
  return origins.map((origin) => ({
    field: 'Third-party frame',
    value: origin,
    status: 'skipped',
    skipReason: `form is in a third-party frame (${origin}); not filled`,
  }));
}
