/**
 * Writes dist/kit-build.json: a hash of the sources this build came from.
 *
 * career-kit compares this hash with one it computes from the same files, so it can
 * tell the user when dist/ is older than the source and needs `pnpm build`.
 * The Python side (engine/mira.py) implements the same rules:
 *
 * - files: every regular file under src/ and public/, plus wxt.config.ts,
 *   package.json, pnpm-lock.yaml and scripts/postbuild.cjs
 * - skipped: any path with a `__tests__` segment; everything under src/test/;
 *   any path with a segment that starts with `.` (at any depth, files or
 *   directories, e.g. a stray .DS_Store), so OS clutter never makes the stamp stale
 * - symlinks are never followed or hashed: a symlink (to a file or a directory)
 *   under src/ or public/ is skipped; the four single files must be regular files
 * - order: POSIX relative path, compared as UTF-8 bytes
 * - hash: sha256 over, per file, relpath (UTF-8) + "\0" + raw bytes + "\0"
 */
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const TREES = ['src', 'public'];
const SINGLE_FILES = ['wxt.config.ts', 'package.json', 'pnpm-lock.yaml', 'scripts/postbuild.cjs'];
const OUT = path.join(ROOT, 'dist', 'kit-build.json');

function walk(relDir, out) {
  for (const entry of fs.readdirSync(path.join(ROOT, relDir), { withFileTypes: true })) {
    const rel = `${relDir}/${entry.name}`;
    // Dirent.isDirectory()/isFile() are false for symlinks, so symlinks are skipped.
    if (entry.isDirectory()) walk(rel, out);
    else if (entry.isFile()) out.push(rel);
  }
}

function skipped(rel) {
  const segments = rel.split('/');
  return (
    segments.includes('__tests__') ||
    rel.startsWith('src/test/') ||
    segments.some((segment) => segment.startsWith('.'))
  );
}

function sourceFiles() {
  const files = [];
  for (const tree of TREES) walk(tree, files);
  for (const rel of SINGLE_FILES) {
    if (!fs.lstatSync(path.join(ROOT, rel)).isFile()) throw new Error(`not a file: ${rel}`);
    files.push(rel);
  }
  return files
    .filter((rel) => !skipped(rel))
    .sort((a, b) => Buffer.compare(Buffer.from(a, 'utf8'), Buffer.from(b, 'utf8')));
}

function main() {
  if (!fs.existsSync(path.join(ROOT, 'dist', 'manifest.json'))) {
    console.error('stamp: dist/manifest.json is missing; run `pnpm build`.');
    process.exit(1);
  }
  const files = sourceFiles();
  const hash = crypto.createHash('sha256');
  const sep = Buffer.from([0]);
  for (const rel of files) {
    hash.update(Buffer.from(rel, 'utf8'));
    hash.update(sep);
    hash.update(fs.readFileSync(path.join(ROOT, rel)));
    hash.update(sep);
  }
  const stamp = { source_sha256: hash.digest('hex'), files: files.length };
  fs.writeFileSync(OUT, `${JSON.stringify(stamp, null, 2)}\n`);
  console.log(`  Wrote dist/kit-build.json (${files.length} files)`);
}

main();
