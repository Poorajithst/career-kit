import { createHash } from 'node:crypto';
import { sha256Hex } from '../sha';

describe('sha256Hex', () => {
  it('sha256Hex(%PDF-1.4 test) equals node createHash value', async () => {
    const bytes = new TextEncoder().encode('%PDF-1.4 test');
    const expected = createHash('sha256').update(bytes).digest('hex');
    const got = await sha256Hex(bytes);
    expect(got).toBe(expected);
    expect(got).toMatch(/^[0-9a-f]{64}$/);
  });

  it('hashes the empty input', async () => {
    expect(await sha256Hex(new Uint8Array())).toBe(
      'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    );
  });
});
