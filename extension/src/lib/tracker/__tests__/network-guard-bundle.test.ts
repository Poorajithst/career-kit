/**
 * Network guard, built side. Checks what the browser actually loads:
 * `dist/manifest.json` and every JS, MJS, HTML and CSS file in the build,
 * including bundled dependencies.
 *
 * `pnpm build` (and so `pnpm test:guard`) runs this file right after the build
 * through scripts/guard.cjs with GUARD_REQUIRE_BUILD=1, so a missing or stale
 * build fails there. Plain `pnpm test` skips this file when `dist/` is absent
 * and warns when it is stale.
 */
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import process from 'node:process';
import { checkManifest, scanBundleFile } from './guard/rules';
import { BUNDLE_SINK_PINS } from './guard/allowlists';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../../../..');
const OUT = join(ROOT, 'dist');
const MANIFEST = join(OUT, 'manifest.json');
const built = existsSync(MANIFEST);
const required = process.env.GUARD_REQUIRE_BUILD === '1';

function walk(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) return walk(full);
    return /\.(js|mjs|html|css)$/.test(entry.name) ? [full] : [];
  });
}

/** Files whose change changes the build. Tests and guard rules do not. */
const BUILD_INPUTS = ['wxt.config.ts', 'package.json', 'pnpm-lock.yaml', 'scripts/postbuild.cjs'];

function newestInput(): { file: string; mtime: number } {
  const isTest = (p: string) => p.includes(`${sep}__tests__${sep}`) || /\.test\.tsx?$/.test(p);
  const walkAll = (dir: string): string[] =>
    readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
      const full = join(dir, e.name);
      return e.isDirectory() ? walkAll(full) : [full];
    });
  const files = [
    ...walkAll(join(ROOT, 'src')).filter((f) => !isTest(f)),
    ...walkAll(join(ROOT, 'public')),
    ...BUILD_INPUTS.map((f) => join(ROOT, f)).filter((f) => existsSync(f)),
  ];
  let newest = { file: '', mtime: 0 };
  for (const file of files) {
    const mtime = statSync(file).mtimeMs;
    if (mtime > newest.mtime) newest = { file: relative(ROOT, file), mtime };
  }
  return newest;
}

const newest = built ? newestInput() : { file: '', mtime: 0 };
const stale = built && newest.mtime > statSync(MANIFEST).mtimeMs;
if (stale && !required) {
  console.warn(
    `network-guard-bundle: dist/ is older than ${newest.file}; results describe an old build. Run \`pnpm build\`.`,
  );
}

if (!built) {
  console.warn(
    'network-guard-bundle: SKIPPED, dist/ is missing. Run `pnpm test:guard` (builds first).',
  );
}

describe('network guard: build output', () => {
  it.runIf(required && !built)('build exists when GUARD_REQUIRE_BUILD=1', () => {
    expect(built, 'run pnpm build before the guard').toBe(true);
  });

  it.runIf(required && built)('build is newer than every build input', () => {
    expect(stale, `${newest.file} changed after the last build; run pnpm build`).toBe(false);
  });

  describe.skipIf(!built)('built extension', () => {
    const files = built ? walk(OUT).map((f) => relative(OUT, f).split(sep).join('/')) : [];

    it('built manifest: exact CSP, permissions, hosts, WAR; no external surface', () => {
      const manifest = JSON.parse(readFileSync(MANIFEST, 'utf8')) as Record<string, unknown>;
      expect(checkManifest(manifest)).toEqual([]);
    });

    it('every pinned SW/content-script bundle exists', () => {
      for (const file of Object.keys(BUNDLE_SINK_PINS)) expect(files).toContain(file);
    });

    it('no non-allowlisted URL, pinned sinks unchanged, tracker absent from content scripts', () => {
      const found = files.flatMap((f) => scanBundleFile(f, readFileSync(join(OUT, f), 'utf8')));
      expect(found).toEqual([]);
    });
  });
});
