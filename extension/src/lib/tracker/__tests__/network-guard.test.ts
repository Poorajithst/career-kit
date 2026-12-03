/**
 * Network guard, source side. The extension's
 * only network destination is the local tracker at http://127.0.0.1:5057.
 * Rules and allowlists: ./guard/. Built-bundle side: network-guard-bundle.test.ts.
 * Proof the rules catch regressions: network-guard-probes.test.ts.
 */
import { readdirSync, readFileSync } from 'node:fs';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { CLASSIFIER, checkManifest, scanBundleFile, scanSource } from './guard/rules';
import { TRACKER_ORIGIN } from './guard/allowlists';

vi.mock('wxt', () => ({ defineConfig: (config: unknown) => config }));
vi.mock('@tailwindcss/vite', () => ({ default: () => ({}) }));

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../../../..');
const SOURCE_EXT = /\.(ts|tsx|js|jsx|mjs|cjs|html|css)$/;

function isTestPath(path: string): boolean {
  return path.startsWith(join(ROOT, 'src', 'test') + sep) || /\.test\.(ts|tsx)$/.test(path);
}

function walk(dir: string, ext: RegExp): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) return entry.name === '__tests__' ? [] : walk(full, ext);
    return ext.test(entry.name) && !isTestPath(full) ? [full] : [];
  });
}

const rel = (full: string) => relative(ROOT, full).split(sep).join('/');
const sources = walk(join(ROOT, 'src'), SOURCE_EXT).map((full) => ({
  path: rel(full),
  text: readFileSync(full, 'utf8'),
}));

describe('network guard: source', () => {
  it('walks the source tree', () => {
    expect(sources.length).toBeGreaterThan(50);
    expect(sources.map((s) => s.path)).toContain(CLASSIFIER);
  });

  it('no network sink or non-allowlisted URL anywhere in src', () => {
    expect(sources.flatMap((s) => scanSource(s.path, s.text))).toEqual([]);
  });

  it('public/ ships no non-allowlisted URL', () => {
    const files = walk(join(ROOT, 'public'), /\.(js|mjs|html|css)$/);
    const found = files.flatMap((f) => scanBundleFile(rel(f), readFileSync(f, 'utf8')));
    expect(found).toEqual([]);
  });

  it('wxt.config manifest: exact CSP, permissions, hosts, WAR; no external surface', async () => {
    const config = (await import('../../../../wxt.config')).default as unknown as {
      manifest: Record<string, unknown>;
    };
    expect(checkManifest(config.manifest)).toEqual([]);
    const raw = readFileSync(join(ROOT, 'wxt.config.ts'), 'utf8');
    expect(raw).toContain(`connect-src 'self' ${TRACKER_ORIGIN}`);
    expect(raw).toContain(`'${TRACKER_ORIGIN}/*'`);
    expect(raw).not.toMatch(/externally_connectable/);
  });

  it('classifier keeps the local-only transformers.js settings', () => {
    const classifier = readFileSync(join(ROOT, CLASSIFIER), 'utf8');
    expect(classifier).toContain('env.allowRemoteModels = false;');
    expect(classifier).toContain('env.allowLocalModels = true;');
    expect(classifier).toContain('env.useBrowserCache = false;');
    expect(classifier).toContain("env.backends.onnx.wasm!.wasmPaths = chrome.runtime.getURL('/');");
  });
});
