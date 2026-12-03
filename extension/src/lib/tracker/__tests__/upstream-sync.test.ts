/**
 * `execute.ts` mirrors upstream `executeFill` (background.ts) and must stay in step
 * with it and with what content.ts's FILL handler reads. These source pins fail when an
 * upstream merge changes the injected scripts, the settle wait, the FILL message or the
 * fields content.ts reads, so tracker fills cannot degrade silently. After an
 * upstream merge, re-read execute.ts against background.ts executeFill.
 */
import { readFileSync } from 'node:fs';
import { CONTENT_SCRIPT_FILE, INJECT_SETTLE_MS, PAGE_SCRIPT_FILE } from '../execute';

const background = readFileSync('src/entrypoints/background.ts', 'utf8');
const content = readFileSync('src/entrypoints/content.ts', 'utf8');
const executor = readFileSync('src/lib/tracker/execute.ts', 'utf8');

/** The `{...}` literal that follows `marker` in `src`. */
function objectAfter(src: string, marker: string): string {
  const start = src.indexOf('{', src.indexOf(marker));
  if (src.indexOf(marker) < 0 || start < 0) throw new Error(`${marker} not found`);
  let depth = 0;
  for (let i = start; i < src.length; i++) {
    if (src[i] === '{') depth++;
    if (src[i] === '}' && --depth === 0) return src.slice(start, i + 1);
  }
  throw new Error(`unbalanced object after ${marker}`);
}

/** Top-level keys of an object literal (`key: value` or shorthand `key`). */
function topKeys(literal: string): string[] {
  const keys: string[] = [];
  let depth = 0;
  let expectKey = false;
  for (let i = 0; i < literal.length; i++) {
    const ch = literal[i]!;
    if (ch === '{' || ch === '(' || ch === '[') {
      depth++;
      if (depth === 1) expectKey = true;
      continue;
    }
    if (ch === '}' || ch === ')' || ch === ']') depth--;
    if (depth === 1 && ch === ',') expectKey = true;
    if (depth === 1 && expectKey && /[A-Za-z_$]/.test(ch)) {
      const id = /^[A-Za-z_$][\w$]*/.exec(literal.slice(i))![0];
      keys.push(id);
      i += id.length - 1;
      expectKey = false;
    }
  }
  return keys.sort();
}

const subKeys = (literal: string, key: string) => topKeys(objectAfter(literal, `${key}:`));

describe('upstream sync: execute.ts mirrors background.ts executeFill', () => {
  it('injects the same content-script files, page script in the MAIN world first', () => {
    const files = [...background.matchAll(/files: \['(content-scripts\/[\w.-]+)'\]/g)].map(
      (m) => m[1],
    );
    expect(files).toEqual([PAGE_SCRIPT_FILE, CONTENT_SCRIPT_FILE]);
    expect(background).toMatch(/files: \['content-scripts\/page-script\.js'\],\s*world: 'MAIN'/);
    expect(executor).toMatch(/run\(\[PAGE_SCRIPT_FILE\], 'MAIN'/);
    expect(executor.indexOf('run([PAGE_SCRIPT_FILE]')).toBeLessThan(
      executor.indexOf('run([CONTENT_SCRIPT_FILE]'),
    );
  });

  it('waits the same time after injection', () => {
    const m = /setTimeout\(r, (\d+)\)\);\s*\/\/ Scripts injected/.exec(background);
    expect(m).not.toBeNull();
    expect(Number(m![1])).toBe(INJECT_SETTLE_MS);
  });

  it('sends the same FILL message keys plus strict, and the same settings', () => {
    const upstream = objectAfter(background, 'const fillMessage =');
    const ours = objectAfter(executor, 'const message =');
    expect(topKeys(ours)).toEqual([...topKeys(upstream), 'strict'].sort());
    expect(subKeys(ours, 'settings')).toEqual(subKeys(upstream, 'settings'));
    expect(ours).toMatch(/type: 'FILL'/);
    expect(upstream).toMatch(/type: 'FILL'/);
  });

  it('probes frames with the same DETECT_FORM message', () => {
    expect(background).toContain("{ type: 'DETECT_FORM' }");
    expect(executor).toContain("{ type: 'DETECT_FORM' }");
  });
});

describe('upstream sync: content.ts FILL handler reads only what the executor sends', () => {
  const start = content.indexOf("if (message.type === 'FILL')");
  const handler = content.slice(start);
  const ours = objectAfter(executor, 'const message =');

  it('every message field the handler reads is sent', () => {
    expect(start).toBeGreaterThan(0);
    const read = new Set([...handler.matchAll(/\bmessage\.(\w+)/g)].map((m) => m[1]!));
    expect(read.size).toBeGreaterThan(3);
    for (const key of read) expect(topKeys(ours)).toContain(key);
  });

  it('every settings field the handler reads is sent', () => {
    const read = new Set([...handler.matchAll(/\bsettings\.(\w+)/g)].map((m) => m[1]!));
    expect(read.size).toBeGreaterThan(0);
    for (const key of read) expect(subKeys(ours, 'settings')).toContain(key);
  });

  it('the parser itself sees nested keys correctly', () => {
    expect(topKeys("{ type: 'X', a, b: { c: 1, d: [1, 2] }, e: f(1, 2) }")).toEqual([
      'a',
      'b',
      'e',
      'type',
    ]);
  });
});
