/**
 * Runs the network guard against the finished build in dist/.
 *
 * GUARD_REQUIRE_BUILD=1 makes the bundle test fail instead of skipping when dist/
 * is missing. The variable is set here, not inline in package.json, so the build
 * script works the same on Windows, macOS and Linux.
 */
const { spawnSync } = require('child_process');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const TEST_FILE = 'src/lib/tracker/__tests__/network-guard-bundle.test.ts';

const env = { ...process.env, GUARD_REQUIRE_BUILD: '1' };
// Put the local vitest first on PATH, also when this script is run without pnpm.
const pathKey = Object.keys(env).find((k) => k.toUpperCase() === 'PATH') ?? 'PATH';
env[pathKey] = [path.join(ROOT, 'node_modules', '.bin'), env[pathKey]]
  .filter(Boolean)
  .join(path.delimiter);

const result = spawnSync('vitest', ['run', TEST_FILE], {
  cwd: ROOT,
  env,
  stdio: 'inherit',
  shell: process.platform === 'win32',
});

if (result.error) {
  console.error(`guard: could not start vitest: ${result.error.message}`);
  process.exit(1);
}
process.exit(result.status ?? 1);
