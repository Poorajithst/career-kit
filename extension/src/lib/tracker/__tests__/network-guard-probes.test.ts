/**
 * Self-test for the network guard. Each fixture in fixtures/network-guard-probes
 * is a way to reach the network that a weaker guard would miss. Every probe must
 * produce the expected violation; the clean baseline must produce none.
 */
import { readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { checkManifest, scanBundleFile, scanSource, type Violation } from './guard/rules';
import {
  EXPECTED_CSP,
  EXPECTED_HOST_PERMISSIONS,
  EXPECTED_PERMISSIONS,
  EXPECTED_WEB_ACCESSIBLE_RESOURCES,
} from './guard/allowlists';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(HERE, '../../../..');
const PROBES = join(HERE, 'fixtures', 'network-guard-probes');

interface Probe {
  file: string;
  kind: 'source' | 'source-append' | 'manifest' | 'bundle';
  as?: string;
  expect: string;
}

const probes = JSON.parse(readFileSync(join(PROBES, 'probes.json'), 'utf8')) as Probe[];

function cleanManifest(): Record<string, unknown> {
  const csp = Object.entries(EXPECTED_CSP)
    .map(([name, sources]) => `${name} ${sources.join(' ')}`)
    .join('; ');
  return {
    permissions: [...EXPECTED_PERMISSIONS],
    host_permissions: [...EXPECTED_HOST_PERMISSIONS],
    content_security_policy: { extension_pages: `${csp};` },
    web_accessible_resources: EXPECTED_WEB_ACCESSIBLE_RESOURCES,
    content_scripts: [],
  };
}

function run(probe: Probe): Violation[] {
  const text = readFileSync(join(PROBES, probe.file), 'utf8');
  switch (probe.kind) {
    case 'source':
      return scanSource(probe.as!, text);
    case 'source-append': {
      const original = readFileSync(join(ROOT, probe.as!), 'utf8');
      return scanSource(probe.as!, `${original}\n${text}`);
    }
    case 'manifest':
      return checkManifest({ ...cleanManifest(), ...(JSON.parse(text) as object) });
    case 'bundle':
      return scanBundleFile(probe.as!, text);
  }
}

describe('network guard self-test', () => {
  it('has the reviewer probes', () => {
    expect(probes.length).toBeGreaterThanOrEqual(30);
  });

  it('a clean manifest passes', () => {
    expect(checkManifest(cleanManifest())).toEqual([]);
  });

  it('the unmodified classifier passes', () => {
    const text = readFileSync(join(ROOT, 'src/lib/ml/classifier.ts'), 'utf8');
    expect(scanSource('src/lib/ml/classifier.ts', text)).toEqual([]);
  });

  it.each(probes.map((p) => [`${p.file} as ${p.as ?? p.kind} -> ${p.expect}`, p] as const))(
    'probe %s fails the guard',
    (_name, probe) => {
      const rules = run(probe).map((v) => v.rule);
      expect(rules).toContain(probe.expect);
    },
  );
});
