/**
 * Which posting a tab URL belongs to, computed locally.
 *
 * This mirrors the tracker's `match_key` (contract §6 rules 0–7) so a tab's fill
 * record, and the submit button it carries, follow the packet's posting rather than
 * the site: Lever, Greenhouse and Ashby host every employer on one origin. One fork
 * rule is added for Lever: the key is `<host>/<company>/<posting id>`, so the
 * post-submit `/thanks` page stays within its posting.
 *
 * It decides only what the side panel shows. The tracker's own `match_key` still
 * decides which packet a page matches.
 */
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const DIGITS = /^[0-9]+$/;
const WORKDAY_REQ = /_([a-z0-9][a-z0-9-]*)$/;

interface Parts {
  host: string;
  segments: string[];
  query: URLSearchParams;
}

function parse(raw: string): Parts | null {
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    return null;
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return null;
  const host = url.hostname.toLowerCase().replace(/^www\./, '');
  const path = url.pathname.toLowerCase().replace(/\/{2,}/g, '/');
  return { host, segments: path.split('/').filter(Boolean), query: url.searchParams };
}

const under = (host: string, domain: string) => host === domain || host.endsWith(`.${domain}`);

function greenhouse({ host, segments, query }: Parts): string | null {
  const jid = query.get('gh_jid');
  if (jid && DIGITS.test(jid)) return `greenhouse/${jid}`;
  if (!under(host, 'greenhouse.io')) return null;
  if (segments[1] === 'jobs' && DIGITS.test(segments[2] ?? '')) return `greenhouse/${segments[2]}`;
  const token = query.get('token');
  if (segments[0] === 'embed' && segments[1] === 'job_app' && token && DIGITS.test(token)) {
    return `greenhouse/${token}`;
  }
  return null;
}

function ashby({ host, segments, query }: Parts): string | null {
  const jid = query.get('ashby_jid')?.toLowerCase();
  if (jid && UUID.test(jid)) return `ashby/${jid}`;
  if (host === 'jobs.ashbyhq.com' && UUID.test(segments[1] ?? '')) return `ashby/${segments[1]}`;
  return null;
}

function workday({ host, segments }: Parts): string | null {
  if (!host.endsWith('.myworkdayjobs.com') && !host.endsWith('.myworkdaysite.com')) return null;
  const job = segments.indexOf('job');
  if (job < 0) return null;
  let req: string | null = null;
  for (const seg of segments.slice(job + 1)) {
    const m = WORKDAY_REQ.exec(seg);
    if (m) req = m[1]!;
  }
  return req ? `${host}/_${req}` : null;
}

function others({ host, segments, query }: Parts): string | null {
  if (host.endsWith('.icims.com') && segments[0] === 'jobs' && DIGITS.test(segments[1] ?? '')) {
    return `${host}/jobs/${segments[1]}`;
  }
  if (under(host, 'amazon.jobs')) {
    const i = segments.indexOf('jobs');
    if (i >= 0 && DIGITS.test(segments[i + 1] ?? '')) return `amazon.jobs/jobs/${segments[i + 1]}`;
  }
  if (host === 'apply.careers.microsoft.com' || host.endsWith('.eightfold.ai')) {
    if (segments[0] === 'careers' && segments[1] === 'job' && DIGITS.test(segments[2] ?? '')) {
      return `${host}/job/${segments[2]}`;
    }
    const pid = query.get('pid');
    if (pid && DIGITS.test(pid)) return `${host}/job/${pid}`;
  }
  // Fork rule: a Lever posting is /<company>/<posting id>; /apply, /thanks stay within it.
  if (under(host, 'lever.co') && segments.length >= 2)
    return `${host}/${segments[0]}/${segments[1]}`;
  return null;
}

function generic({ host, segments }: Parts): string {
  const segs = [...segments];
  while (segs.length > 0 && (segs.at(-1) === 'apply' || segs.at(-1) === 'application')) segs.pop();
  return segs.length > 0 ? `${host}/${segs.join('/')}` : host;
}

/** The posting key of a URL, or null when it is not an http(s) URL. */
export function postingKey(url: string): string | null {
  const parts = parse(url);
  if (!parts) return null;
  return greenhouse(parts) ?? ashby(parts) ?? workday(parts) ?? others(parts) ?? generic(parts);
}

/** Both URLs belong to the same posting (and both have a key). */
export function samePosting(a: string, b: string): boolean {
  const ka = postingKey(a);
  return ka !== null && ka === postingKey(b);
}
