/* global RequestInit */
/**
 * Tracker client (contract §1, §3). Service worker only: `createTrackerClient`
 * throws in any other context, so the token never reaches a content script.
 *
 * The only destination is TRACKER_ORIGIN; every path is built here from fixed
 * operations and validated ids, never from a message field (no confused deputy).
 * Requests never carry cookies, never follow redirects and time out after 8 s.
 */
import type { z } from 'zod';
import {
  candidatesSchema,
  claimAckSchema,
  envelopeSchema,
  matchSchema,
  prefilledAckSchema,
  profileSchema,
  submittedAckSchema,
} from './schemas';
import { assertServiceWorker } from './sw-only';
import { isValidTrackerToken } from './token';
import type {
  Candidate,
  ClaimAck,
  FillReport,
  PacketMatch,
  PrefilledAck,
  ResumeDownload,
  SubmittedAck,
  TrackerError,
  TrackerErrorKind,
  TrackerProfile,
  TrackerResult,
} from './types';

export const TRACKER_ORIGIN = 'http://127.0.0.1:5057';
export const TRACKER_BASE = `${TRACKER_ORIGIN}/api/v1`;
export const OFFLINE_MESSAGE =
  'Tracker is not running at 127.0.0.1:5057. Start it with python3 engine/web.py; nothing was filled.';

const TIMEOUT_MS = 8000;
const MAX_URL = 2048;
/** A 7 MB PDF is ~9.3 MB as base64, under content.ts's 10 MB fill-value ceiling. */
export const MAX_RESUME_BYTES = 7_000_000;

export type FetchLike = (url: string, init: RequestInit) => Promise<Response>;

export interface TrackerClient {
  getProfile(): Promise<TrackerResult<TrackerProfile>>;
  matchPacket(url: string, packetId?: number): Promise<TrackerResult<PacketMatch>>;
  getResume(packetId: number): Promise<TrackerResult<ResumeDownload>>;
  postPrefilled(packetId: number, report: FillReport): Promise<TrackerResult<PrefilledAck>>;
  claim(packetId: number): Promise<TrackerResult<ClaimAck>>;
  postSubmitted(
    packetId: number,
    url?: string,
    mode?: 'manual' | 'auto',
  ): Promise<TrackerResult<SubmittedAck>>;
}

interface Ctx {
  token: string;
  fetchImpl?: FetchLike;
}

interface Op {
  method: 'GET' | 'POST';
  path: string;
  body?: unknown;
  accept?: string;
}

function fail(kind: TrackerErrorKind, status: number, code: string, message: string): TrackerError {
  return { ok: false, kind, status, code, message };
}

const offline = () => fail('offline', 0, 'offline', OFFLINE_MESSAGE);
const invalid = (status: number, message: string) =>
  fail('server', status, 'invalid_response', message);
const rejected = (message: string) => fail('validation', 0, 'validation', message);

function kindFor(status: number): TrackerErrorKind {
  if (status === 401) return 'unauthorized';
  if (status === 404) return 'not_found';
  if (status === 409) return 'conflict';
  if (status === 400 || status === 413) return 'validation';
  return 'server';
}

function isPacketId(id: number): boolean {
  return Number.isSafeInteger(id) && id > 0;
}

function isHttpUrl(url: string): boolean {
  if (url.length > MAX_URL) return false;
  try {
    const protocol = new URL(url).protocol;
    return protocol === 'http:' || protocol === 'https:';
  } catch {
    return false;
  }
}

function requestInit(token: string, op: Op): RequestInit {
  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
    Accept: op.accept ?? 'application/json',
  };
  const init: RequestInit = {
    method: op.method,
    headers,
    credentials: 'omit',
    cache: 'no-store',
    redirect: 'error',
    referrerPolicy: 'no-referrer',
    signal: AbortSignal.timeout(TIMEOUT_MS),
  };
  if (op.method === 'POST') {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(op.body ?? {});
  }
  return init;
}

/** The one place a request leaves the extension. `path` is always built in this file. */
function send(ctx: Ctx, op: Op): Promise<Response> {
  const init = requestInit(ctx.token, op);
  if (ctx.fetchImpl) return ctx.fetchImpl(`${TRACKER_BASE}${op.path}`, init);
  return fetch(`${TRACKER_ORIGIN}/api/v1${op.path}`, init);
}

async function readJson<T>(res: Response, schema: z.ZodType<T>): Promise<TrackerResult<T>> {
  let body: unknown;
  try {
    body = await res.json();
  } catch (err) {
    if (err instanceof DOMException && /Timeout|Abort/.test(err.name)) return offline();
    return invalid(res.status, 'The tracker answered with something that is not JSON.');
  }
  const env = envelopeSchema.safeParse(body);
  if (!env.success)
    return invalid(res.status, 'The tracker answer has no {ok, data, error} envelope.');
  const { ok, data, error } = env.data;
  if (res.ok && ok) {
    const parsed = schema.safeParse(data);
    if (!parsed.success)
      return invalid(res.status, 'The tracker answer does not match the contract.');
    return { ok: true, data: parsed.data };
  }
  const status = res.status;
  const result = fail(
    res.ok ? 'server' : kindFor(status),
    status,
    error?.code ?? 'unknown',
    error?.message ?? `HTTP ${status}`,
  );
  return data === null || data === undefined ? result : { ...result, data };
}

function resumeFilename(disposition: string | null): string | null {
  const m = /filename="([^"]+)"|filename=([^;\s]+)/i.exec(disposition ?? '');
  const raw = m?.[1] ?? m?.[2];
  if (!raw) return null;
  const base = raw.split(/[\\/]/).pop() ?? '';
  // eslint-disable-next-line no-control-regex
  return /^[^\u0000-\u001f\u007f]{1,251}\.pdf$/i.test(base) ? base : null;
}

async function readResume(res: Response): Promise<TrackerResult<ResumeDownload>> {
  if (!res.ok) return (await readJson(res, envelopeSchema)) as TrackerError;
  const type = res.headers.get('Content-Type') ?? '';
  const sha = res.headers.get('X-Resume-SHA256') ?? '';
  const filename = resumeFilename(res.headers.get('Content-Disposition'));
  if (!type.toLowerCase().startsWith('application/pdf')) {
    return invalid(res.status, 'The tracker did not send a PDF.');
  }
  if (!/^[0-9a-fA-F]{64}$/.test(sha) || !filename) {
    return invalid(res.status, 'The resume download has no SHA-256 header or file name.');
  }
  if (Number(res.headers.get('Content-Length') ?? 0) > MAX_RESUME_BYTES) {
    return invalid(res.status, 'The resume is larger than 7 MB.');
  }
  let buf: ArrayBuffer;
  try {
    buf = await res.arrayBuffer();
  } catch {
    return offline();
  }
  if (buf.byteLength > MAX_RESUME_BYTES)
    return invalid(res.status, 'The resume is larger than 7 MB.');
  return {
    ok: true,
    data: { bytes: new Uint8Array(buf), sha256Header: sha.toLowerCase(), filename },
  };
}

async function call<T>(ctx: Ctx, op: Op, read: (res: Response) => Promise<TrackerResult<T>>) {
  let res: Response;
  try {
    res = await send(ctx, op);
  } catch {
    return offline();
  }
  return read(res);
}

function matchPath(url: string, packetId?: number): string {
  const query = `url=${encodeURIComponent(url)}`;
  return packetId === undefined
    ? `/packets/match?${query}`
    : `/packets/match?${query}&packet_id=${packetId}`;
}

/** Candidates of an `ambiguous_match` error (one or more; contract v1.1), else null. */
export function ambiguousCandidates(err: TrackerError): Candidate[] | null {
  if (err.code !== 'ambiguous_match') return null;
  const parsed = candidatesSchema.safeParse((err.data as { candidates?: unknown })?.candidates);
  return parsed.success ? parsed.data : null;
}

export function createTrackerClient(token: string, fetchImpl?: FetchLike): TrackerClient {
  assertServiceWorker('The tracker client');
  if (!isValidTrackerToken(token)) throw new Error('The tracker token is missing or malformed.');
  const ctx: Ctx = { token, fetchImpl };
  const json =
    <T>(schema: z.ZodType<T>) =>
    (res: Response) =>
      readJson(res, schema);
  const badId = async () => rejected('Packet ids are positive integers.');

  return {
    getProfile: () =>
      call(ctx, { method: 'GET', path: '/profile' }, json(profileSchema)) as Promise<
        TrackerResult<TrackerProfile>
      >,
    matchPacket: async (url, packetId) => {
      if (!isHttpUrl(url)) return rejected('Only http(s) pages can be matched to a packet.');
      if (packetId !== undefined && !isPacketId(packetId)) return badId();
      return call(ctx, { method: 'GET', path: matchPath(url, packetId) }, json(matchSchema));
    },
    getResume: async (packetId) => {
      if (!isPacketId(packetId)) return badId();
      const path = `/packets/${packetId}/resume`;
      return call(ctx, { method: 'GET', path, accept: 'application/pdf' }, readResume);
    },
    postPrefilled: async (packetId, report) => {
      if (!isPacketId(packetId)) return badId();
      const op: Op = { method: 'POST', path: `/packets/${packetId}/prefilled`, body: report };
      return call(ctx, op, json(prefilledAckSchema));
    },
    claim: async (packetId) => {
      if (!isPacketId(packetId)) return badId();
      const op: Op = { method: 'POST', path: `/packets/${packetId}/claim`, body: {} };
      return call(ctx, op, json(claimAckSchema));
    },
    postSubmitted: async (packetId, url, mode) => {
      if (!isPacketId(packetId)) return badId();
      const body = {
        ...(url !== undefined && isHttpUrl(url) ? { url } : {}),
        ...(mode !== undefined ? { mode } : {}),
      };
      const op: Op = { method: 'POST', path: `/packets/${packetId}/submitted`, body };
      return call(ctx, op, json(submittedAckSchema));
    },
  };
}
